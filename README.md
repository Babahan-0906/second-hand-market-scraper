# Second-Hand Market Scraper

Watches Korean second-hand markets (번개장터, 당근마켓, 중고나라) for MacBook Pros
matching a spec (M2 or newer, 32GB+ RAM, in a price range, posted recently) and sends a
clickable desktop notification for each new match.

## Install

```bash
pip install -r requirements.txt
```

## Configure

Edit `config.py`:

```python
SEARCH_QUERY = "맥북 프로"
PRICE_MIN = 1000000
PRICE_MAX = 2100000
MIN_CHIP_GENERATION = 2   # skip M1
MAX_LISTING_AGE_DAYS = 30 # skip stale posts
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

Copy `macbook-scraper.service` and `macbook-scraper.timer` to
`~/.config/systemd/user/`, then:

```bash
systemctl --user enable --now macbook-scraper.timer
journalctl --user -u macbook-scraper.service -f
```
