import json
import os
import re
import argparse
import config
from bunjang import fetch_bunjang_listings
from daangn import fetch_daangn_listings
from joongna import fetch_joongna_listings
from notifier import notify_match

# Regex patterns for filtering
# Exclude Intel models and older years
RE_INTEL = re.compile(r'\b(intel|인텔|i7|i9|2019|2018|2017|2016|2015)\b', re.IGNORECASE)

# Ensure it's Apple Silicon
RE_APPLE_SILICON = re.compile(r'\b(m1|m2|m3|m4)\b', re.IGNORECASE)

def parse_ram_from_text(text):
    """Parses RAM candidates from text and returns a list of matched RAM integers."""
    ram_candidates = []
    
    # 1. Number + GB/G/기가/Gib + RAM/메모리/Memory/ram (e.g., "16g 램", "32기가 메모리")
    pattern1 = re.compile(r'(\d+)\s*(?:gb|g|기가|gib)?\s*(?:램|메모리|memory|ram)', re.IGNORECASE)
    for match in pattern1.finditer(text):
        ram_candidates.append(int(match.group(1)))
        
    # 2. RAM/메모리/Memory + particles + number + unit (e.g., "메모리는 96기가", "램 16g")
    pattern2 = re.compile(r'(?:램|메모리|ram|memory)[가-힣a-zA-Z]*\s*[:\-\s]?\s*(\d+)\s*(?:gb|g|기가|gib)?', re.IGNORECASE)
    for match in pattern2.finditer(text):
        ram_candidates.append(int(match.group(1)))
        
    # 3. Standalone RAM sizes with unit (8, 16, 18, 24, 32, 36, 48, 64, 96 GB)
    pattern3 = re.compile(r'\b(8|16|18|24|32|36|48|64|96)\s*(?:gb|g|기가|gib)', re.IGNORECASE)
    for match in pattern3.finditer(text):
        ram_candidates.append(int(match.group(1)))
        
    # 4. Check for 128GB RAM (excluding SSD false positives)
    pattern4 = re.compile(r'\b128\s*(?:gb|g|기가|gib)', re.IGNORECASE)
    for match in pattern4.finditer(text):
        # We only reject if 128 is explicitly linked to storage keywords
        # e.g., "ssd 128gb", "128gb ssd", "저장공간 128g"
        ssd_pattern = re.compile(
            r'(?:ssd|저장공간|하드|hdd|sata|nvme)[ \t]*[:\- \t]?[ \t]*128|128[ \t]*(?:gb|g|기가|gib)?[ \t]*(?:ssd|저장공간|하드|hdd|sata|nvme)',
            re.IGNORECASE
        )
        if not ssd_pattern.search(text):
            ram_candidates.append(128)
            
    valid_ram_sizes = {8, 16, 18, 24, 32, 36, 48, 64, 96, 128}
    return [size for size in ram_candidates if size in valid_ram_sizes]

def parse_ram_size(title, description):
    """
    Parses RAM size from title and description.
    Returns the maximum RAM size found if it fits criteria (>=32GB), otherwise None.
    """
    combined = f"{title}\n{description}"
    rams = parse_ram_from_text(combined)
    max_ram = max(rams) if rams else None
    return max_ram if max_ram and max_ram >= 32 else None

def check_macbook_match(item):
    """
    Applies logic filters to verify if the listing is an Apple Silicon MacBook Pro with >=32GB RAM.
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
        
    # 2. Verify it is a MacBook Pro and NOT a MacBook Air (unless title clearly lists "Pro")
    if "pro" not in title_lower and "프로" not in title:
        if "pro" not in desc_lower and "프로" not in desc_lower:
            return False, "Not a MacBook Pro model (no 'Pro' keyword)"
            
    if ("air" in title_lower or "에어" in title) and not ("pro" in title_lower or "프로" in title):
        return False, "Excluding MacBook Air model"
        
    # 3. Ignore Intel models (strictly)
    if RE_INTEL.search(combined_text):
        intel_match = RE_INTEL.search(combined_text).group(0)
        return False, f"Intel model detected ({intel_match})"
        
    # 4. Ensure it has Apple Silicon mention
    if not RE_APPLE_SILICON.search(combined_text):
        return False, "No Apple Silicon chip mention (M1/M2/M3/M4)"
        
    # 5. Parse RAM from combined text (checking both title and description)
    desc_rams = parse_ram_from_text(combined_text)
    if not desc_rams:
        return False, "No valid RAM size found in title or description"
        
    max_ram = max(desc_rams)
    if max_ram < 32:
        return False, f"Parsed RAM size {max_ram}GB is < 32GB"
        
    # Handle false comparison cases: e.g. "I selling 16GB, upgraded to 32GB"
    # If both a lower RAM (8/16/18/24) and a higher RAM (>=32) are present in the text:
    lower_rams = [r for r in desc_rams if r < 32]
    if lower_rams and max_ram >= 32:
        # Check if the description contains upgrade/change context
        upgrade_keywords = ["업그레이드", "기변", "넘어", "바꾸", "새로", "구매", "upgrade", "changed"]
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
    parser = argparse.ArgumentParser(description="Second-hand market scraper for MacBook Pro 32GB+")
    parser.add_argument("--dry-run", action="store_true", help="Run search and filtering without sending notifications or saving state")
    args = parser.parse_args()
    
    print(f"=== MacBook Pro Scraper Run Start: {config.SEARCH_QUERY} ===")
    
    # 1. Fetch listings from Bunjang, Danggeun, and Joonggonara
    print("Fetching listings from Bunjang...")
    bunjang_items = fetch_bunjang_listings()
    print(f"Bunjang returned {len(bunjang_items)} normalized items.")
    
    print("Fetching listings from Danggeun...")
    daangn_items = fetch_daangn_listings()
    print(f"Danggeun returned {len(daangn_items)} normalized items.")
    
    print("Fetching listings from Joonggonara...")
    joongna_items = fetch_joongna_listings()
    print(f"Joonggonara returned {len(joongna_items)} normalized items.")
    
    all_items = bunjang_items + daangn_items + joongna_items
    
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
