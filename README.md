# second-hand-market-scraper

monitors bunjang and danggeun for macbook pros (apple silicon, >=32gb ram, 1.0m–1.8m krw). triggers clickable desktop notifications.

## setup & config

configure values in `config.py`:
```python
SEARCH_QUERY = "맥북 프로"
PRICE_MIN = 1000000
PRICE_MAX = 1800000
```

## commands

run commands under user systemd manager (no sudo required):

```bash
# status & logs
systemctl --user status macbook-scraper.timer
journalctl --user -u macbook-scraper.service -n 50 -f

# trigger manual run
systemctl --user start macbook-scraper.service

# stop or disable
systemctl --user stop macbook-scraper.timer
systemctl --user disable macbook-scraper.timer

# enable & start
systemctl --user enable --now macbook-scraper.timer
```
