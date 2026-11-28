import requests
import json
import random
import re
import time
from bs4 import BeautifulSoup
from datetime import datetime
import urllib.parse
import hashlib
import config

# Search results carry site-relative hrefs; notifications need absolute links.
DAANGN_ORIGIN = "https://www.daangn.com"

# Seconds to wait between seed-region requests. Firing every region back to back
# from one IP is what gets a run throttled, so pace them and vary the gap rather
# than hitting the site on a metronome.
REGION_DELAY_MIN = 3.0
REGION_DELAY_MAX = 7.0

# A search that Danggeun really pins carries dozens of listings from the pinned
# neighborhood and the ones beside it; its Seoul fallback carries a handful.
MIN_NEARBY_ARTICLES = 10

def _buy_sell_routes(routes_data):
    """Yields the loaderData entries belonging to the buy-sell search route.

    Danggeun serves this under a route key that has changed over time
    ("routes/kr.buy-sell._index" -> "routes/kr.search.buy-sell._index"), so match
    on shape instead of a fixed path."""
    for route_key, route_val in routes_data.items():
        if isinstance(route_val, dict) and "buy-sell" in route_key:
            yield route_val

def extract_articles(routes_data):
    """Pulls the buy-sell article list out of the Remix loader data.

    The article container has carried more than one name, so try each. Returns
    None when nothing recognizable is present, so the caller can tell a layout
    change apart from a genuinely empty result."""
    found = None
    for route_val in _buy_sell_routes(routes_data):
        # Current shape: {"buySellArticles": [...]}
        articles = route_val.get("buySellArticles")
        if articles is None:
            # Older shape: {"allPage": {"fleamarketArticles": [...]}}
            all_page = route_val.get("allPage")
            if isinstance(all_page, dict):
                articles = all_page.get("fleamarketArticles")
        if isinstance(articles, list):
            found = articles if found is None else found + articles
    return found

def count_product_ads(routes_data):
    """Counts the sponsored slots the search page came back with.

    Used only to tell a throttled response apart from an empty one: see
    fetch_daangn_region."""
    total = 0
    for route_val in _buy_sell_routes(routes_data):
        ads = route_val.get("productAds")
        if isinstance(ads, list):
            total += len(ads)
    return total

def count_nearby_articles(routes_data, articles):
    """Counts articles whose seller is in the pinned neighborhood or one the page
    lists beside it.

    Used only to tell a pinned response apart from the Seoul fallback: see
    fetch_daangn_region."""
    names = set()
    for route_val in _buy_sell_routes(routes_data):
        pinned = route_val.get("searchRegion")
        if isinstance(pinned, dict):
            names.add(pinned.get("name"))
        for region in route_val.get("nearbyRegions") or []:
            if isinstance(region, dict):
                names.add(region.get("name"))
    names.discard(None)
    total = 0
    for art in articles:
        region = art.get("region")
        if isinstance(region, dict) and region.get("name") in names:
            total += 1
    return total

def fetch_daangn_region(region_id, query, expect_local=False):
    """Queries Danggeun search for `query` pinned to a single neighborhood id.

    Returns a list of normalized listings, or None if the region could not be
    read at all, so the caller can report how much of the run actually landed."""
    query_encoded = urllib.parse.quote(query)
    # Hit the canonical buy-sell endpoint directly with the region pinned via `in=`.
    url = f"https://www.daangn.com/kr/buy-sell/?search={query_encoded}&in={region_id}"

    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7"
    }
    
    try:
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code != 200:
            print(f"[Danggeun] Region {region_id}: failed to load search page: Status {response.status_code}")
            return None
            
        response.encoding = "utf-8"
        soup = BeautifulSoup(response.text, "html.parser")
        scripts = soup.find_all("script")
        
        remix_text = None
        for s in scripts:
            if s.string and "window.__remixContext" in s.string:
                remix_text = s.string
                break
                
        if not remix_text:
            print(f"[Danggeun] Region {region_id}: Remix context script not found in HTML response.")
            return None
            
        # Extract the JSON block from window.__remixContext = {...};
        match = re.search(r'window\.__remixContext\s*=\s*(\{.*?\});', remix_text, re.DOTALL)
        if not match:
            match = re.search(r'window\.__remixContext\s*=\s*(\{.*\})', remix_text, re.DOTALL)
            
        if not match:
            print("[Danggeun] Failed to parse Remix context JS syntax via regex.")
            return None
            
        json_str = match.group(1)
        
        # Balance braces to extract clean JSON
        brace_count = 0
        end_idx = 0
        for idx, char in enumerate(json_str):
            if char == '{':
                brace_count += 1
            elif char == '}':
                brace_count -= 1
                if brace_count == 0:
                    end_idx = idx + 1
                    break
        if end_idx > 0:
            json_str = json_str[:end_idx]
            
        context = json.loads(json_str)

        routes_data = context.get("state", {}).get("loaderData", {})
        articles = extract_articles(routes_data)
        if articles is None:
            # Danggeun has renamed both the route key and the article container
            # before, and a missing key looks exactly like "no listings" unless we
            # say so: shout here rather than silently reporting zero results.
            print(f"[Danggeun] Region {region_id}: no known article container in "
                  f"loaderData (keys: {list(routes_data.keys())}). Site layout may have changed.")
            return None

        # A throttled request comes back as HTTP 200 with a structurally valid
        # page whose article list and ad slots are both empty. A search that is
        # genuinely empty still carries sponsored slots, so treat the both-empty
        # case as a block instead of silently reporting zero listings.
        if not articles and count_product_ads(routes_data) == 0:
            print(f"[Danggeun] Region {region_id}: no articles and no ad slots — "
                  f"request looks throttled rather than genuinely empty.")
            return None

        # Danggeun sometimes answers a pinned search with its 역삼동 (Seoul)
        # results while still labelling the page with the pinned region, so a
        # search meant to find local listings checks that it actually got some.
        if expect_local and count_nearby_articles(routes_data, articles) < MIN_NEARBY_ARTICLES:
            print(f"[Danggeun] Region {region_id}: almost no listings from nearby "
                  f"neighborhoods — Danggeun likely served its Seoul fallback instead.")
            return None

        results = []
        for art in articles:
            # Extract basic data
            art_id = art.get("id")
            title = art.get("title", "")
            href = art.get("href", "")
            status = art.get("status", "") # "Ongoing" is active
            created_at_str = art.get("createdAt", "")
            description = art.get("content", "")
            
            # Skip if status is not active (Ongoing)
            if status != "Ongoing":
                continue
                
            # Parse price
            try:
                price = int(float(art.get("price", 0)))
            except (ValueError, TypeError):
                continue
                
            # Filter by price range
            if not (config.PRICE_MIN <= price <= config.PRICE_MAX):
                continue
                
            # The article's own "region" is the seller's neighborhood, which is what
            # we want, and differs from the seed region we pinned the search to.
            region = art.get("region")
            location = region.get("name", "") if isinstance(region, dict) else ""

            # Normalize created_at
            # Danggeun gives: "2026-06-10T18:35:36.868+09:00"
            created_iso = created_at_str
            if created_at_str:
                try:
                    # Remove timezone offset for standard parsing or use isoformat directly
                    # Standard ISO strings can be compared directly
                    pass
                except Exception:
                    created_iso = datetime.now().isoformat()
            else:
                created_iso = datetime.now().isoformat()
                
            # Extract clean slug/id from the path
            # Path is /kr/buy-sell/slug-here/
            # hash() is salted per process, so fall back to a stable digest instead:
            # an unstable id would re-notify the same listing on every run.
            if art_id:
                clean_id = art_id.strip("/").split("/")[-1]
            else:
                clean_id = f"art_{hashlib.sha1(title.encode('utf-8')).hexdigest()[:12]}"
            
            results.append({
                "id": f"daangn_{clean_id}",
                "title": title,
                "price": price,
                "url": urllib.parse.urljoin(DAANGN_ORIGIN, href) if href else "",
                "image_url": art.get("thumbnail", ""),
                "description": description,
                "location": location or "전국",
                "created_at": created_iso,
                "platform": "Danggeun"
            })

        return results

    except Exception as e:
        print(f"[Danggeun] Region {region_id}: error occurred while fetching listings: {e}")
        return None

def fetch_daangn_listings():
    """Queries Danggeun across all seed regions plus the nearby region and returns merged, deduped listings."""
    searches = [(region_id, config.SEARCH_QUERY, False) for region_id in config.DAANGN_SEED_REGIONS]
    if config.DAANGN_NEARBY_REGION:
        searches.append((config.DAANGN_NEARBY_REGION, config.DAANGN_NEARBY_QUERY, True))

    merged = {}
    unread = 0
    for idx, (region_id, query, expect_local) in enumerate(searches):
        if idx:
            time.sleep(random.uniform(REGION_DELAY_MIN, REGION_DELAY_MAX))
        region_items = fetch_daangn_region(region_id, query, expect_local)
        if region_items is None:
            unread += 1
            continue
        for item in region_items:
            # Dedupe by normalized id: the same article can surface from multiple seed regions.
            merged.setdefault(item["id"], item)

    if unread:
        # Without this line a throttled run is indistinguishable in the log from
        # a run where Danggeun simply had nothing to show.
        print(f"[Danggeun] {unread} of {len(searches)} regions "
              f"could not be read this run.")

    results = list(merged.values())
    # Sort by created_at descending
    results.sort(key=lambda x: x["created_at"], reverse=True)
    return results

if __name__ == "__main__":
    # Test fetch
    print("Testing Danggeun fetch...")
    items = fetch_daangn_listings()
    print(f"Fetched {len(items)} items.")
    if items:
        print(f"Sample: {items[0]['title']} - {items[0]['price']} KRW")
        print(f"URL: {items[0]['url']}")
