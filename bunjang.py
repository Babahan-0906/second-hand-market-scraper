import requests
import concurrent.futures
from datetime import datetime
import config

def fetch_bunjang_detail(pid):
    """Fetches a Bunjang listing's detail record, or {} on failure.

    Search results carry no description or location, so both come from here."""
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
            return data.get("data", {}).get("product", {}) or {}
    except Exception as e:
        print(f"[Bunjang] Error fetching detail for {pid}: {e}")
    return {}

def fetch_bunjang_listings():
    """Queries Bunjang for recent MacBook Pro listings and returns normalized candidate items."""
    url = "https://api.bunjang.co.kr/api/search/v8/web/search"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
    }
    params = {
        "q": config.SEARCH_QUERY,
        # The search API refuses requests without the policy key the web client
        # gets from /api/search/v8/pw/product/specs/keyword.
        "policyKey": "pw.product.keyword",
        "sort": "latest",
        "size": 60,
    }

    try:
        response = requests.get(url, headers=headers, params=params, timeout=10)
        if response.status_code != 200:
            print(f"[Bunjang] Search failed with status code {response.status_code}")
            return []

        data = response.json()
        grid = (data.get("data", {}).get("responses", {})
                .get("mainGrid", {}).get("searchResponse"))
        if grid is None:
            print("[Bunjang] No mainGrid in search response. API layout may have changed.")
            return []
        raw_items = grid.get("data") or []

        candidates = []
        for item in raw_items:
            # The grid also carries non-product blocks, which have no pid.
            pid = item.get("pid")
            if not pid or item.get("ad"):
                continue

            try:
                price = int(item.get("price", 0))
            except (ValueError, TypeError):
                continue

            if not (config.PRICE_MIN <= price <= config.PRICE_MAX):
                continue
            if item.get("status") != "SELLING":
                continue

            candidates.append({
                "pid": pid,
                "title": item.get("name", ""),
                "price": price,
                "image_url": item.get("productImage", "").replace("{res}", "840").replace("{cnt}", "1"),
                "updated_at": item.get("updatedAt", ""),
            })

        if not candidates:
            return []

        print(f"[Bunjang] Fetching details for {len(candidates)} candidate listings...")
        results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            future_to_cand = {executor.submit(fetch_bunjang_detail, cand["pid"]): cand for cand in candidates}
            for future in concurrent.futures.as_completed(future_to_cand):
                cand = future_to_cand[future]
                detail = future.result()

                results.append({
                    "id": f"bunjang_{cand['pid']}",
                    "title": cand["title"],
                    "price": cand["price"],
                    "url": f"https://m.bunjang.co.kr/products/{cand['pid']}",
                    "image_url": cand["image_url"],
                    "description": detail.get("description", ""),
                    "location": detail.get("geoLabel", ""),
                    "created_at": cand["updated_at"] or datetime.now().isoformat(),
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
