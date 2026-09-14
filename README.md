# Second-Hand Market Scraper

Monitors Bunjang, Danggeun, and Joonggonara for MacBook Pros (Apple Silicon, >=32GB RAM, 1.0M–2.1M KRW). Triggers clickable desktop notifications.

## Setup & Config

Configure values in `config.py`:
```python
SEARCH_QUERY = "맥북 프로"
PRICE_MIN = 1000000
PRICE_MAX = 2100000
```

## Commands

Run commands under the user systemd manager (no sudo required):

```bash
# Check status & logs
systemctl --user status macbook-scraper.timer
journalctl --user -u macbook-scraper.service -n 50 -f

# Trigger manual run
systemctl --user start macbook-scraper.service

# Stop or disable
systemctl --user stop macbook-scraper.timer
systemctl --user disable macbook-scraper.timer

# Enable & start on boot
systemctl --user enable --now macbook-scraper.timer
```
