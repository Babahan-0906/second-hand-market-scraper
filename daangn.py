import requests
import json
import re
from bs4 import BeautifulSoup
from datetime import datetime
import urllib.parse
import hashlib
import config

# Search results carry site-relative hrefs; notifications need absolute links.
DAANGN_ORIGIN = "https://www.daangn.com"

def extract_articles(routes_data):
    """Pulls the buy-sell article list out of the Remix loader data.

    Danggeun serves this under a route key that has changed over time
    ("routes/kr.buy-sell._index" -> "routes/kr.search.buy-sell._index") and under
    more than one container name, so match on shape instead of a fixed path.
    Returns None when nothing recognizable is present, so the caller can tell a
    layout change apart from a genuinely empty result."""
    found = None
    for route_key, route_val in routes_data.items():
        if not isinstance(route_val, dict) or "buy-sell" not in route_key:
            continue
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

def fetch_daangn_region(region_id):
    """Queries Danggeun Market search pinned to a single neighborhood id and returns normalized listings."""
    query_encoded = urllib.parse.quote(config.SEARCH_QUERY)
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
            return []
            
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
            return []
            
        # Extract the JSON block from window.__remixContext = {...};
        match = re.search(r'window\.__remixContext\s*=\s*(\{.*?\});', remix_text, re.DOTALL)
        if not match:
            match = re.search(r'window\.__remixContext\s*=\s*(\{.*\})', remix_text, re.DOTALL)
            
        if not match:
            print("[Danggeun] Failed to parse Remix context JS syntax via regex.")
            return []
            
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
            return []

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
        return []

def fetch_daangn_listings():
    """Queries Danggeun across all seed regions (config.DAANGN_SEED_REGIONS) and returns merged, deduped listings."""
    merged = {}
    for region_id in config.DAANGN_SEED_REGIONS:
        region_items = fetch_daangn_region(region_id)
        for item in region_items:
            # Dedupe by normalized id: the same article can surface from multiple seed regions.
            merged.setdefault(item["id"], item)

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
