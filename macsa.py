import re
import html
import json
import concurrent.futures
import requests
import config

MACSA_ORIGIN = "https://macsa.kr"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7"
}

RE_CARD_PRICE = re.compile(r'^([\d,]+)만원$')


def flight_rows(html):
    """Decodes the Next.js RSC payload embedded in a page into {row id: value}."""
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', html, re.S)
    payload = "".join(json.loads(f'"{c}"') for c in chunks)
    rows = {}
    for line in payload.split("\n"):
        m = re.match(r'^([0-9a-f]+):(.*)$', line, re.S)
        if not m:
            continue
        try:
            rows[m.group(1)] = json.loads(m.group(2))
        except ValueError:
            pass
    return rows


def _is_element(node):
    return isinstance(node, list) and len(node) == 4 and node[0] == "$" and isinstance(node[3], dict)


def _texts(node, rows, out):
    """Collects the rendered text of an element tree, following row references.
    Image alt text is kept too: it is the only place a card names the model line."""
    if isinstance(node, bool) or node is None:
        return
    if isinstance(node, (int, float)):
        out.append(str(node))
    elif isinstance(node, str):
        if re.match(r'^\$L?[0-9a-f]+$', node):
            ref = rows.get(node.lstrip("$L"))
            if ref is not None:
                _texts(ref, rows, out)
        elif not node.startswith("$"):
            out.append(node)
    elif _is_element(node):
        if node[3].get("alt"):
            out.append(node[3]["alt"])
        _texts(node[3].get("children"), rows, out)
    elif isinstance(node, list):
        for child in node:
            _texts(child, rows, out)


def extract_cards(rows):
    """Returns {listing path: [card text, ...]} for every listing card in the page."""
    cards = {}

    def walk(node):
        if _is_element(node) and str(node[3].get("href", "")).startswith("/listings/"):
            out = []
            _texts(node[3].get("children"), rows, out)
            cards.setdefault(node[3]["href"], out)
        if isinstance(node, list):
            for child in node:
                walk(child)
        elif isinstance(node, dict):
            for child in node.values():
                walk(child)

    for row in rows.values():
        walk(row)
    return cards


def parse_card(texts):
    """Reads model line, RAM, storage, area and price from a card's text, or None.

    A card renders as: image alt ("MacBook Pro"), seller title, RAM, "GB", "·",
    storage, ["·", chip bin], grade, ["🔋", battery, "%"], area, price."""
    price = RE_CARD_PRICE.match(texts[-1]) if texts else None
    try:
        gb = next(i for i in range(1, len(texts)) if texts[i] == "GB" and texts[i - 1].isdigit())
    except StopIteration:
        return None
    if not price or not texts[0].startswith("MacBook") or gb + 3 >= len(texts):
        return None
    return {
        "line": texts[0],
        "ram": int(texts[gb - 1]),
        "storage": texts[gb + 2],
        "location": texts[-2],
        "price": int(price.group(1).replace(",", "")) * 10000,
    }


def fetch_macsa_detail(path):
    """Returns (page title, JSON-LD Product record) for a listing, or ("", {}) on failure.

    The page title is MacSa's own structured name for the machine, e.g.
    'MacBook M3 Pro 16" 36GB/1TB', which cards do not show."""
    try:
        res = requests.get(MACSA_ORIGIN + path, headers=HEADERS, timeout=10)
        if res.status_code != 200:
            return "", {}
        title = re.search(r'<title>(.*?)</title>', res.text, re.S)
        title = html.unescape(title.group(1)).split(" | ")[0] if title else ""
        for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', res.text, re.S):
            data = json.loads(block)
            for entry in data if isinstance(data, list) else [data]:
                if entry.get("@type") == "Product":
                    return title, entry
        return title, {}
    except Exception as e:
        print(f"[MacSa] Error fetching detail for {path}: {e}")
    return "", {}


def fetch_macsa_listings():
    """Reads MacSa's newest listings from its home page and returns normalized items.

    The site's search is rendered client-side from /api/, which robots.txt
    disallows, so the home page's "최신 매물" grid is the crawlable feed."""
    try:
        res = requests.get(MACSA_ORIGIN + "/", headers=HEADERS, timeout=10)
        if res.status_code != 200:
            print(f"[MacSa] Failed to load home page: Status {res.status_code}")
            return []

        cards = extract_cards(flight_rows(res.text))
        if not cards:
            print("[MacSa] No listing cards found on home page. Site layout may have changed.")
            return []

        candidates = []
        for path, texts in cards.items():
            card = parse_card(texts)
            if card is None:
                continue
            if not (config.PRICE_MIN <= card["price"] <= config.PRICE_MAX):
                continue
            candidates.append((path, card))

        if not candidates:
            return []

        print(f"[MacSa] Fetching details for {len(candidates)} candidate listings...")
        results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            details = executor.map(fetch_macsa_detail, [path for path, _ in candidates])
            for (path, card), (page_title, detail) in zip(candidates, details):
                offer = detail.get("offers") or {}
                if offer.get("availability", "").rsplit("/", 1)[-1] not in ("", "InStock"):
                    continue
                images = detail.get("image") or [""]
                # MacSa's structured name leads the title so the chip and RAM
                # are always present; the seller's own wording goes in the description.
                name = page_title.replace("MacBook", card["line"], 1) if page_title else \
                    f"{card['line']} {card['ram']}GB {card['storage']}"
                results.append({
                    "id": f"macsa_{path.rsplit('/', 1)[-1]}",
                    "title": name,
                    "price": int(offer.get("price") or card["price"]),
                    "url": MACSA_ORIGIN + path,
                    "image_url": images[0] if isinstance(images, list) else images,
                    "description": f"{detail.get('name', '')}\n{detail.get('description', '')}".strip(),
                    "location": card["location"],
                    # Listing pages carry no posting date.
                    "created_at": None,
                    "platform": "MacSa"
                })
        return results

    except Exception as e:
        print(f"[MacSa] Error occurred while fetching listings: {e}")
        return []


if __name__ == "__main__":
    print("Testing MacSa fetch...")
    items = fetch_macsa_listings()
    print(f"Fetched {len(items)} items.")
    if items:
        print(f"Sample: {items[0]['title']} - {items[0]['price']} KRW")
        print(f"URL: {items[0]['url']}")
