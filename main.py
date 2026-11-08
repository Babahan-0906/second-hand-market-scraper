import json
import os
import re
import argparse
import urllib.parse
from datetime import datetime, timezone
import config
from bunjang import fetch_bunjang_listings
from daangn import fetch_daangn_listings, DAANGN_ORIGIN
from joongna import fetch_joongna_listings
from macsa import fetch_macsa_listings
from notifier import notify_match

# Regex patterns for filtering

# A GB unit. The ascii spellings must not run into another letter, so GPU core
# counts ("24GPU", "18GPU") are never read as RAM sizes, while Korean particles
# trailing 기가 ("96기가입니다") stay allowed.
UNIT = r'(?:(?:gb|gib|g)(?![a-z])|기가)'

# Ordered longest-first so "128" is never matched as "12" + "8".
VALID_RAM_SIZES = (128, 96, 64, 48, 36, 32, 24, 18, 16, 8)
RAM_ALT = "|".join(str(s) for s in VALID_RAM_SIZES)

# Words that mark a number as storage rather than memory.
STORAGE_WORDS = r'ssd|저장공간|저장용량|용량|하드|hdd|sata|nvme|외장'

# Hard Intel evidence: always disqualifying, wherever it appears.
RE_INTEL_HARD = re.compile(r'(intel|인텔|코어\s*i[3579]|\bi[3579]\b)', re.IGNORECASE)
# Intel-era model years. Only meaningful in a title, where a bare year names the
# model; in a description it is usually just a purchase date or unrelated.
RE_INTEL_YEAR = re.compile(r'\b(2015|2016|2017|2018|2019)\b')

# Apple Silicon chip, capturing the generation. No trailing \b, so glued spellings
# ("M1pro", "m2max") match; the leading \b still keeps it out of part numbers like
# "A2485" or "MVVK2KH".
RE_CHIP_GEN = re.compile(r'\bm([1-9])(?!\d)', re.IGNORECASE)

# Max-tier chips were never sold below these RAM sizes, so the chip name alone
# proves the listing qualifies even when the seller never states the memory.
RE_MAX_CHIP = re.compile(r'\bm([1-9])\s*(?:max|맥스)\b', re.IGNORECASE)
MAX_CHIP_MIN_RAM = {1: 32, 2: 32, 3: 36, 4: 36}

# Chip with its Pro/Max tier. A spaced Korean "프로" is left out because "M4 프로"
# usually means a MacBook Pro with the base M4, not an M4 Pro chip.
RE_CHIP_TIER = re.compile(r'\bm([1-9])(?!\d)(?:\s*-?\s*(pro|max|맥스)|(프로))', re.IGNORECASE)

# Wanted-to-buy posts and dealer ads: matched against the title only, where these
# words are unambiguous (a description may well say "부품용은 아닙니다").
RE_EXCLUDE_TITLE = re.compile(r'(삽니다|구합니다|구해요|구매합니다|(?<!구)매입|부품용|침수)')

def _storage_adjacent(text, start, end):
    """True if a storage keyword sits immediately beside the match, e.g. "SSD 128G"
    or "128gb ssd". Only direct adjacency counts: in "32GB 512GB SSD" the SSD
    belongs to the 512, so the 32 is still RAM."""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end == -1:
        line_end = len(text)
    before = text[line_start:start]
    after = text[end:line_end]
    if re.search(r'(?:' + STORAGE_WORDS + r')\s*[:\-]?\s*$', before, re.IGNORECASE):
        return True
    if re.search(r'^\s*[:\-]?\s*(?:' + STORAGE_WORDS + r')', after, re.IGNORECASE):
        return True
    return False

def parse_ram_from_text(text):
    """Parses RAM candidates from text and returns a list of matched RAM integers."""
    ram_candidates = []

    # 1. Number + optional unit + RAM/메모리/Memory (e.g., "16g 램", "32기가 메모리")
    pattern1 = re.compile(r'(\d+)\s*' + UNIT + r'?\s*(?:램|메모리|memory|ram)', re.IGNORECASE)
    for match in pattern1.finditer(text):
        ram_candidates.append(int(match.group(1)))

    # 2. RAM/메모리/Memory + particles + number + optional unit (e.g., "메모리는 96기가", "램 16g")
    pattern2 = re.compile(r'(?:램|메모리|\bram|\bmemory)[가-힣a-zA-Z]*\s*[:\-\s]?\s*(\d+)\s*' + UNIT + r'?', re.IGNORECASE)
    for match in pattern2.finditer(text):
        ram_candidates.append(int(match.group(1)))

    # 3. Standalone RAM size with a unit, unless a storage keyword claims it
    pattern3 = re.compile(r'\b(' + RAM_ALT + r')\s*' + UNIT, re.IGNORECASE)
    for match in pattern3.finditer(text):
        if not _storage_adjacent(text, match.start(), match.end()):
            ram_candidates.append(int(match.group(1)))

    # 4. Unitless RAM/storage shorthand common in Korean listings: "32 512gb",
    #    "32/1TB", "/16/1tb". The second number identifies the first as RAM.
    pattern4 = re.compile(
        r'\b(' + RAM_ALT + r')\s*[/\\|]?\s*'
        r'(?:(?:256|512|1024)\s*(?:gb|gib|g)?|(?:1|2|4|8)\s*(?:t|tb|테라))\b',
        re.IGNORECASE
    )
    for match in pattern4.finditer(text):
        ram_candidates.append(int(match.group(1)))

    valid = set(VALID_RAM_SIZES)
    return [size for size in ram_candidates if size in valid]

def parse_chip_generation(title, description):
    """Returns the Apple Silicon generation as an int, or None if none is named.

    The title is authoritative: it names the machine for sale, while a description
    may mention other generations in passing ("M4보다 저렴합니다")."""
    for text in (title, description):
        generations = [int(m.group(1)) for m in RE_CHIP_GEN.finditer(text)]
        if generations:
            return max(generations)
    return None

def parse_chip_tier(title, description, generation):
    """Returns "Pro", "Max" or "" for the named generation, title first."""
    for text in (title, description):
        tiers = set()
        for m in RE_CHIP_TIER.finditer(text):
            if int(m.group(1)) == generation:
                tier = (m.group(2) or m.group(3)).lower()
                tiers.add("Max" if tier in ("max", "맥스") else "Pro")
        if tiers:
            return "Max" if "Max" in tiers else "Pro"
    return ""

def required_ram(generation, tier):
    """Minimum RAM for this chip: config.MIN_RAM_GB unless the chip has its own floor."""
    chip = f"M{generation} {tier}".strip()
    return min(config.CHIP_MIN_RAM_GB.get(chip, config.MIN_RAM_GB), config.MIN_RAM_GB)

def implied_min_ram(text):
    """Returns the RAM floor guaranteed by the chip name, or None if not a Max chip."""
    match = RE_MAX_CHIP.search(text)
    return MAX_CHIP_MIN_RAM.get(int(match.group(1))) if match else None

def parse_ram_size(title, description):
    """
    Parses RAM size from title and description.
    Returns the maximum RAM size found if it is at least config.MIN_RAM_GB, otherwise None.
    """
    combined = f"{title}\n{description}"
    rams = parse_ram_from_text(combined)
    max_ram = max(rams) if rams else None
    return max_ram if max_ram and max_ram >= config.MIN_RAM_GB else None

def parse_created_at(value):
    """Parses a listing timestamp into an aware datetime, or None if unusable.

    The three scrapers disagree on format: Danggeun sends ISO with a "Z" or a
    "+09:00" offset, while Bunjang and Joonggonara send naive local time."""
    if not value:
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    # A naive timestamp came from a scraper working in local time.
    return parsed.astimezone() if parsed.tzinfo is None else parsed

def listing_age_days(item):
    """Age of a listing in days, or None when it has no usable timestamp."""
    posted = parse_created_at(item.get("created_at"))
    if posted is None:
        return None
    return (datetime.now(timezone.utc) - posted).total_seconds() / 86400

def check_macbook_match(item):
    """
    Applies logic filters to verify if the listing is an Apple Silicon MacBook Pro with enough RAM.
    Returns (is_match, reason).
    """
    title = item.get("title", "")
    description = item.get("description", "")
    price = item.get("price", 0)

    title_lower = title.lower()
    desc_lower = description.lower()
    combined_text = f"{title_lower}\n{desc_lower}"

    # 1. Price check
    if price > config.PRICE_MAX:
        return False, f"Price {price:,} KRW exceeds limit ({config.PRICE_MAX:,} KRW)"
    if price < config.PRICE_MIN:
        return False, f"Price {price:,} KRW below limit ({config.PRICE_MIN:,} KRW)"

    # 2. Drop stale listings. Missing timestamps pass, rather than silently
    #    dropping everything if a scraper stops reporting dates.
    age_days = listing_age_days(item)
    if age_days is not None and age_days > config.MAX_LISTING_AGE_DAYS:
        return False, f"Posted {age_days:.0f} days ago (limit {config.MAX_LISTING_AGE_DAYS} days)"

    # 3. Drop wanted-to-buy posts, dealer ads, and parts units
    exclude_match = RE_EXCLUDE_TITLE.search(title)
    if exclude_match:
        return False, f"Not a sale listing ({exclude_match.group(0)})"

    # 4. Verify it is a MacBook Pro and NOT a MacBook Air (unless title clearly lists "Pro")
    if "pro" not in title_lower and "프로" not in title and "mbp" not in title_lower:
        if "pro" not in desc_lower and "프로" not in desc_lower and "mbp" not in desc_lower:
            return False, "Not a MacBook Pro model (no 'Pro' keyword)"

    if ("air" in title_lower or "에어" in title) and not ("pro" in title_lower or "프로" in title):
        return False, "Excluding MacBook Air model"

    # 5. Ignore Intel models (strictly)
    intel_match = RE_INTEL_HARD.search(combined_text) or RE_INTEL_YEAR.search(title)
    if intel_match:
        return False, f"Intel model detected ({intel_match.group(0)})"

    # 6. Ensure it has Apple Silicon, recent enough to be worth the money
    chip_gen = parse_chip_generation(title_lower, desc_lower)
    if chip_gen is None:
        return False, "No Apple Silicon chip mention (M1, M2, ...)"
    if chip_gen < config.MIN_CHIP_GENERATION:
        return False, f"M{chip_gen} is older than the M{config.MIN_CHIP_GENERATION} minimum"

    # 7. Parse RAM from combined text (checking both title and description)
    desc_rams = parse_ram_from_text(combined_text)
    if not desc_rams:
        # Sellers often omit memory on Max-tier machines, where it is implied anyway.
        implied = implied_min_ram(combined_text)
        if implied:
            return True, f"Matching MacBook Pro (Max chip implies >={implied}GB RAM, not stated)"
        return False, "No valid RAM size found in title or description"

    tier = parse_chip_tier(title_lower, desc_lower, chip_gen)
    min_ram = required_ram(chip_gen, tier)
    max_ram = max(desc_rams)
    if max_ram < min_ram:
        chip = f"M{chip_gen} {tier}".strip()
        return False, f"Parsed RAM size {max_ram}GB is < {min_ram}GB required for {chip}"

    # Handle false comparison cases: e.g. "I selling 16GB, upgraded to 32GB".
    # Skipped when the title itself states a qualifying size, since the title
    # describes the unit for sale and the description is the one telling a story.
    title_rams = parse_ram_from_text(title_lower)
    title_qualifies = bool(title_rams) and max(title_rams) >= min_ram
    lower_rams = [r for r in desc_rams if r < min_ram]
    if lower_rams and not title_qualifies:
        # Check if the description contains upgrade/change context
        upgrade_keywords = ["업그레이드", "기변", "넘어", "바꾸", "upgrade", "changed"]
        if any(k in desc_lower for k in upgrade_keywords):
            return False, f"False comparison: mentions {lower_rams}GB alongside upgrade to {max_ram}GB"

    return True, f"Matching MacBook Pro ({max_ram}GB RAM)"

def is_matching_macbook(title, description):
    """Legacy wrapper for backward compatibility and testing."""
    item = {
        "title": title,
        "description": description,
        "price": (config.PRICE_MIN + config.PRICE_MAX) // 2
    }
    match, _ = check_macbook_match(item)
    return match

def load_seen_listings():
    """Loads already-seen listings from JSON file, migrating old style IDs to full http URLs."""
    if not os.path.exists(config.SEEN_LISTINGS_FILE):
        return set()
    try:
        with open(config.SEEN_LISTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            migrated = set()
            for entry in data:
                if entry.startswith("bunjang_"):
                    pid = entry.replace("bunjang_", "")
                    migrated.add(f"https://m.bunjang.co.kr/products/{pid}")
                elif entry.startswith("daangn_"):
                    pid = entry.replace("daangn_", "")
                    migrated.add(f"https://www.daangn.com/articles/{pid}")
                elif entry.startswith("/"):
                    # Danggeun hrefs were stored as site-relative paths before.
                    migrated.add(urllib.parse.urljoin(DAANGN_ORIGIN, entry))
                else:
                    migrated.add(entry)
            return migrated
    except Exception as e:
        print(f"Error loading seen listings: {e}")
        return set()

def save_seen_listings(seen_set):
    """Saves seen listings to JSON file."""
    try:
        with open(config.SEEN_LISTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(sorted(list(seen_set)), f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"Error saving seen listings: {e}")

def main():
    parser = argparse.ArgumentParser(description="Second-hand market scraper for MacBook Pros")
    parser.add_argument("--dry-run", action="store_true", help="Run search and filtering without sending notifications or saving state")
    args = parser.parse_args()
    
    print(f"=== MacBook Pro Scraper Run Start: {config.SEARCH_QUERY} ===")
    
    # 1. Fetch listings from Bunjang, Danggeun, Joonggonara, and MacSa
    print("Fetching listings from Bunjang...")
    bunjang_items = fetch_bunjang_listings()
    print(f"Bunjang returned {len(bunjang_items)} normalized items.")
    
    print("Fetching listings from Danggeun...")
    daangn_items = fetch_daangn_listings()
    print(f"Danggeun returned {len(daangn_items)} normalized items.")
    
    print("Fetching listings from Joonggonara...")
    joongna_items = fetch_joongna_listings()
    print(f"Joonggonara returned {len(joongna_items)} normalized items.")

    print("Fetching listings from MacSa...")
    macsa_items = fetch_macsa_listings()
    print(f"MacSa returned {len(macsa_items)} normalized items.")

    all_items = bunjang_items + daangn_items + joongna_items + macsa_items
    
    # 2. Filter matches
    matches = []
    print("\n--- Detailed Filtering Log ---")
    for item in all_items:
        title = item.get("title", "")
        price = item.get("price", 0)
        platform = item.get("platform", "")
        
        is_match, reason = check_macbook_match(item)
        print(f"[{platform}] Title: {title[:55]}... | Price: {price:,} KRW")
        print(f"           Verdict: {'[MATCH]' if is_match else '[IGNORED]'} - {reason}")
        
        if is_match:
            matches.append(item)
            
    print(f"-------------------------------\nFiltering complete. Found {len(matches)} matching listings.")
    
    # 3. Process matches
    if args.dry_run:
        print("\n--- DRY RUN RESULTS ---")
        for idx, item in enumerate(matches, 1):
            print(f"{idx}. [{item['platform']}] {item['title']}")
            print(f"   Price: {item['price']:,} KRW")
            print(f"   Location: {item['location']}")
            print(f"   URL: {item['url']}")
            print(f"   Description Snippet: {item['description'][:150].strip()}...")
            print("-" * 50)
    else:
        seen_set = load_seen_listings()
        new_matches_count = 0
        
        for item in matches:
            item_url = item["url"]
            if item_url not in seen_set:
                print(f"[NEW MATCH] Found item: {item['title']} on {item['platform']} - {item['price']:,} KRW")
                notify_match(item)
                seen_set.add(item_url)
                new_matches_count += 1
                
        if new_matches_count > 0:
            save_seen_listings(seen_set)
            print(f"Sent {new_matches_count} new notifications and updated seen list.")
        else:
            print("No new matching listings since last run.")
            
    print("=== MacBook Pro Scraper Run Complete ===")

if __name__ == "__main__":
    main()
