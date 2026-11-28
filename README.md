# Second-Hand Market Scraper

Watches Korean second-hand markets (번개장터, 당근마켓, 중고나라, 맥사) for MacBook Pros
matching a spec (M2 or newer, 32GB+ RAM or an M4/M5 Pro with 24GB, in a price range, posted
recently) and sends a clickable desktop notification for each new match.

## Install

```bash
pip install -r requirements.txt
```

## Configure

Edit `config.py`:

```python
SEARCH_QUERY = "맥북 프로"
PRICE_MIN = 1000000
PRICE_MAX = 2400000
MIN_CHIP_GENERATION = 2   # skip M1
MIN_RAM_GB = 32
CHIP_MIN_RAM_GB = {"M4 Pro": 24, "M5 Pro": 24}  # chips accepted with less than MIN_RAM_GB
MAX_LISTING_AGE_DAYS = 30 # skip stale posts
DAANGN_NEARBY_REGION = 5810  # extra Danggeun search near KAIST; None to skip
```

Set `ENABLE_TELEGRAM = True` with `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`
in the environment to also send Telegram messages.

## Run

```bash
python main.py            # run once, notify on new matches
python main.py --dry-run  # print matches, notify nothing, save nothing
python -m unittest        # run filter tests
```

## Run on a timer

The timer is no longer installed, so the scraper only runs when started by
hand. To bring it back:

`macbook-scraper.service.in` is a template: it carries no checkout path or
interpreter of its own, so generate the real unit from it. Run this from the
checkout directory, which is what `$PWD` picks up:

```bash
mkdir -p ~/.config/systemd/user
sed "s|@CHECKOUT_DIR@|$PWD|g; s|@PYTHON@|$(command -v python3)|g" \
    macbook-scraper.service.in > ~/.config/systemd/user/macbook-scraper.service
cp macbook-scraper.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now macbook-scraper.timer
journalctl --user -u macbook-scraper.service -f
```

Re-run the `sed` line after moving the checkout or switching interpreters.

## Danggeun throttling

Danggeun answers a throttled request with HTTP 200 and a structurally valid page
whose article list and ad slots are both empty, which is indistinguishable from a
genuine miss unless you look for it. The scraper treats that both-empty shape as
a block, paces its seed-region requests instead of firing them back to back, and
logs how many regions it failed to read:

```
[Danggeun] Region 6035: no articles and no ad slots - request looks throttled rather than genuinely empty.
[Danggeun] 5 of 7 regions could not be read this run.
```

Seeing that on most runs means the source IP is being throttled, not that nobody
is selling anything.

## Danggeun nearby search

Besides the nationwide search, each run searches Danggeun once more pinned to
`DAANGN_NEARBY_REGION` (구성동, the KAIST campus), so listings within pickup
range show up even when the nationwide results never reach them. That search
uses `DAANGN_NEARBY_QUERY` ("맥북") rather than `SEARCH_QUERY`: Danggeun ignores
the region pin for "맥북 프로" and returns the same nationwide list everywhere,
but honours it for "맥북". The usual filters still drop the Airs that the
broader keyword brings in.

Even for "맥북", Danggeun sometimes answers with its 역삼동 (Seoul) results while
still labelling the page as 구성동. The scraper counts that response as unread
rather than reporting no local listings, and the next run usually gets through:

```
[Danggeun] Region 5810: almost no listings from nearby neighborhoods — Danggeun likely served its Seoul fallback instead.
```

To pin the search somewhere else, open a Danggeun search in the browser, pick
the neighborhood, and copy the number from the `in=` parameter in the URL.

## MacSa coverage

MacSa's search is rendered in the browser from `/api/`, which its robots.txt
disallows, so the scraper reads the 20 newest listings on the home page instead.
At the 10-minute timer interval that keeps up unless more than 20 MacBooks are
listed between runs. MacSa listings carry no posting date, so the age filter
never drops them; `seen_listings.json` still stops repeat notifications.
