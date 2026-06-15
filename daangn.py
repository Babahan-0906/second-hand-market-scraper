import requests
import json
import re
from bs4 import BeautifulSoup
from datetime import datetime
import urllib.parse
import config

def fetch_daangn_listings():
    """Queries Danggeun Market public search and returns normalized listings."""
    query_encoded = urllib.parse.quote(config.SEARCH_QUERY)
    url = f"https://www.daangn.com/search/{query_encoded}/"
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7"
    }
    
    try:
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code != 200:
            print(f"[Danggeun] Failed to load search page: Status {response.status_code}")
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
            print("[Danggeun] Remix context script not found in HTML response.")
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
        
        # Navigate to fleamarketArticles
        routes_data = context.get("state", {}).get("loaderData", {})
        buy_sell_data = routes_data.get("routes/kr.buy-sell._index", {})
        articles = buy_sell_data.get("allPage", {}).get("fleamarketArticles", [])
        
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
                
            # Extract region name
            region_name = art.get("region", {}).get("name", "")
            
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
            clean_id = art_id.strip("/").split("/")[-1] if art_id else f"art_{hash(title)}"
            
            results.append({
                "id": f"daangn_{clean_id}",
                "title": title,
                "price": price,
                "url": href,
                "image_url": art.get("thumbnail", ""),
                "description": description,
                "location": region_name,
                "created_at": created_iso,
                "platform": "Danggeun"
            })
            
        # Sort by created_at descending
        results.sort(key=lambda x: x["created_at"], reverse=True)
        return results
        
    except Exception as e:
        print(f"[Danggeun] Error occurred while fetching listings: {e}")
        return []

if __name__ == "__main__":
    # Test fetch
    print("Testing Danggeun fetch...")
    items = fetch_daangn_listings()
    print(f"Fetched {len(items)} items.")
    if items:
        print(f"Sample: {items[0]['title']} - {items[0]['price']} KRW")
        print(f"URL: {items[0]['url']}")
