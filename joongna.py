import requests
import json
import re
import urllib.parse
from datetime import datetime
import concurrent.futures
import config

def extract_react_query_data(html, target_key):
    """finds and parses react query state blocks matching a target key in the queryKey list."""
    escaped_start = '{\\"state\\":{\\"mutations\\":[],\\"queries\\":'
    idx = 0
    while True:
        idx = html.find(escaped_start, idx)
        if idx == -1:
            break
        
        # extract a chunk and clean it
        chunk = html[idx:idx+350000]
        chunk = chunk.replace('\\"', '"').replace('\\\\', '\\')
        
        # balance braces to find valid json
        brace_count = 0
        end_idx = 0
        for i, char in enumerate(chunk):
            if char == '{':
                brace_count += 1
            elif char == '}':
                brace_count -= 1
                if brace_count == 0:
                    end_idx = i + 1
                    break
        
        if end_idx > 0:
            try:
                data = json.loads(chunk[:end_idx])
                queries = data.get("state", {}).get("queries", [])
                for q in queries:
                    q_key = q.get("queryKey", [])
                    if q_key and q_key[0] == target_key:
                        return q.get("state", {}).get("data", {})
            except Exception:
                pass
        idx += len(escaped_start)
    return None

def fetch_joongna_detail(seq):
    """fetches and extracts the full description of a single joonggonara product."""
    url = f"https://web.joongna.com/product/{seq}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "text/html"
    }
    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            detail_data = extract_react_query_data(res.text, "getProductDetail")
            if detail_data and "data" in detail_data:
                product_data = detail_data["data"]
                return product_data.get("productDescription", "")
    except Exception as e:
        print(f"[Joonggonara] Error fetching detail for seq {seq}: {e}")
    return ""

def fetch_joongna_listings():
    """queries joonggonara standalone search and returns normalized listings."""
    query_encoded = urllib.parse.quote(config.SEARCH_QUERY)
    url = f"https://web.joongna.com/search/{query_encoded}"
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "text/html",
        "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7"
    }
    
    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code != 200:
            print(f"[Joonggonara] Failed to load search page: Status {res.status_code}")
            return []
            
        search_data = extract_react_query_data(res.text, "postSearchProduct")
        if not search_data or "data" not in search_data:
            print("[Joonggonara] Failed to parse query search data from page.")
            return []
            
        items = search_data["data"].get("items", [])
        candidates = []
        
        for item in items:
            seq = item.get("seq")
            title = item.get("title", "")
            price = item.get("price", 0)
            
            # filter by price range first
            if not (config.PRICE_MIN <= price <= config.PRICE_MAX):
                continue
                
            location = " ".join(item.get("locationNames", [])) if item.get("locationNames") else item.get("mainLocationName", "")
            
            # parse date string to iso format
            sort_date = item.get("sortDate", "")
            created_iso = datetime.now().isoformat()
            if sort_date:
                try:
                    created_iso = datetime.strptime(sort_date, "%Y-%m-%d %H:%M:%S").isoformat()
                except Exception:
                    pass
                    
            candidates.append({
                "seq": seq,
                "title": title,
                "price": price,
                "image_url": item.get("url", ""),
                "location": location,
                "created_at": created_iso
            })
            
        if not candidates:
            return []
            
        # fetch descriptions in parallel
        print(f"[Joonggonara] Fetching details for {len(candidates)} candidate listings...")
        results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            future_to_cand = {executor.submit(fetch_joongna_detail, cand["seq"]): cand for cand in candidates}
            for future in concurrent.futures.as_completed(future_to_cand):
                cand = future_to_cand[future]
                description = future.result()
                
                results.append({
                    "id": f"joongna_{cand['seq']}",
                    "title": cand["title"],
                    "price": cand["price"],
                    "url": f"https://web.joongna.com/product/{cand['seq']}",
                    "image_url": cand["image_url"],
                    "description": description,
                    "location": cand["location"],
                    "created_at": cand["created_at"],
                    "platform": "Joonggonara"
                })
                
        # sort by created_at descending
        results.sort(key=lambda x: x["created_at"], reverse=True)
        return results
        
    except Exception as e:
        print(f"[Joonggonara] Error occurred while fetching listings: {e}")
        return []

if __name__ == "__main__":
    # test fetch
    print("Testing Joonggonara fetch...")
    items = fetch_joongna_listings()
    print(f"Fetched {len(items)} items.")
    if items:
        print(f"Sample: {items[0]['title']} - {items[0]['price']} KRW")
        print(f"Description: {items[0]['description'][:200]}")
        print(f"URL: {items[0]['url']}")
