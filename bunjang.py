import requests
import concurrent.futures
from datetime import datetime
import config

def fetch_bunjang_detail(pid):
    """Fetches details for a specific Bunjang listing to get its description."""
    url = f"https://api.bunjang.co.kr/api/pms/v3/products-detail/{pid}"
    headers = {
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    params = {
        "viewerUid": -1
    }
    try:
        response = requests.get(url, headers=headers, params=params, timeout=10)
        if response.status_code == 200:
            data = response.json()
            product = data.get("data", {}).get("product", {})
            return product.get("description", "")
    except Exception as e:
        print(f"[Bunjang] Error fetching detail for {pid}: {e}")
    return ""

def fetch_bunjang_listings():
    """Queries Bunjang for recent MacBook Pro listings and returns normalized candidate items."""
    url = "https://api.bunjang.co.kr/api/1/find_v2.json"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
    }
    params = {
        "q": config.SEARCH_QUERY,
        "order": "date",
        "n": 30,
        "page": 0,
        "req_ref": "search",
        "stat_device": "w",
        "version": 4
    }
    
    try:
        response = requests.get(url, headers=headers, params=params, timeout=10)
        if response.status_code != 200:
            print(f"[Bunjang] Search failed with status code {response.status_code}")
            return []
            
        data = response.json()
        raw_items = data.get("list", [])
        
        candidates = []
        for item in raw_items:
            # Basic validation
            pid = item.get("pid")
            name = item.get("name", "")
            status = item.get("status") # "0" usually means active/available
            
            if not pid:
                continue
                
            # Parse price
            try:
                price = int(item.get("price", 0))
            except (ValueError, TypeError):
                continue
                
            # Apply basic filtering (price range & status)
            if not (config.PRICE_MIN <= price <= config.PRICE_MAX):
                continue
            if status != "0":
                continue
                
            candidates.append({
                "pid": pid,
                "title": name,
                "price": price,
                "image_url": item.get("product_image", "").replace("{res}", "840").replace("{cnt}", "1"),
                "location": item.get("location", ""),
                "update_time": item.get("update_time", 0)
            })
            
        if not candidates:
            return []
            
        # Fetch descriptions in parallel
        print(f"[Bunjang] Fetching details for {len(candidates)} candidate listings...")
        results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            # Map futures
            future_to_cand = {executor.submit(fetch_bunjang_detail, cand["pid"]): cand for cand in candidates}
            for future in concurrent.futures.as_completed(future_to_cand):
                cand = future_to_cand[future]
                description = future.result()
                
                # Normalize Bunjang image url templates if any
                img = cand["image_url"]
                
                results.append({
                    "id": f"bunjang_{cand['pid']}",
                    "title": cand["title"],
                    "price": cand["price"],
                    "url": f"https://m.bunjang.co.kr/products/{cand['pid']}",
                    "image_url": img,
                    "description": description,
                    "location": cand["location"],
                    "created_at": datetime.fromtimestamp(cand["update_time"]).isoformat() if cand["update_time"] else datetime.now().isoformat(),
                    "platform": "Bunjang"
                })
                
        # Sort by creation time descending (newest first)
        results.sort(key=lambda x: x["created_at"], reverse=True)
        return results
        
    except Exception as e:
        print(f"[Bunjang] Error occurred while fetching listings: {e}")
        return []

if __name__ == "__main__":
    # Test fetch
    import sys
    print("Testing Bunjang fetch...")
    items = fetch_bunjang_listings()
    print(f"Fetched {len(items)} items.")
    if items:
        print(f"Sample: {items[0]['title']} - {items[0]['price']} KRW")
