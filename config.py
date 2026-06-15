import os

# Scraper Settings
SEARCH_QUERY = "맥북 프로"
PRICE_MIN = 1000000      # Lower bound to filter out accessories, cases, and dummy listings
PRICE_MAX = 1800000     # Upper bound (1.8 million KRW)

# Seen listings database file
SEEN_LISTINGS_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 
    "seen_listings.json"
)

# Notification Config
# Toggles for notifications
ENABLE_TELEGRAM = False  # Set to True and fill details below to enable Telegram
ENABLE_DESKTOP = True    # Enables local Linux desktop notification (using notify-send)

# Telegram Bot Credentials (only required if ENABLE_TELEGRAM is True)
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
