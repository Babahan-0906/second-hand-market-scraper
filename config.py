import os

# Scraper Settings
SEARCH_QUERY = "맥북 프로"
PRICE_MIN = 1000000      # Lower bound to filter out accessories, cases, and dummy listings
PRICE_MAX = 2400000     # Upper bound (2.4 million KRW)

# Oldest Apple Silicon generation worth a notification. M1 machines (M1 Pro and
# M1 Max included) are old enough now that they are not worth the money, so the
# floor is M2. Set to 1 to see M1 listings again.
MIN_CHIP_GENERATION = 2

# Smallest unified memory worth a notification.
MIN_RAM_GB = 32

# Chips worth having with less memory than MIN_RAM_GB, keyed "M<gen> <tier>".
# M4 Pro and newer at 24GB outperform the older Pro chips at 32GB.
CHIP_MIN_RAM_GB = {"M4 Pro": 24, "M5 Pro": 24}

# Ignore listings posted longer ago than this. Bunjang and Joonggonara return
# newest-first, but Danggeun's search returns a backlog going back years, and a
# listing still up after a month is usually stale or overpriced.
MAX_LISTING_AGE_DAYS = 30

# Danggeun (당근마켓) is hyperlocal: every search is pinned to a single neighborhood
# via the `in=` query param, and with no region given the server geo-pins to whatever
# neighborhood its own IP resolves to. To cover listings from all over Korea we query
# several busy metro neighborhoods per run and merge/dedupe the results.
# Each value is a Danggeun leaf "동" region dbId (only the numeric id matters in `in=`).
DAANGN_SEED_REGIONS = [
    6035,  # 서울 강남구 역삼동
    6494,  # 인천 남동구 간석동
    1260,  # 경기 수원시 장안구 파장동
    5678,  # 대구 중구 계산동1가
    5900,  # 부산 남구 용호동
    5552,  # 광주 서구 금호동
    1140,  # 대전 서구 내동
]

# One more Danggeun search pinned near KAIST, so listings within pickup range are
# not crowded out of the nationwide results. It needs its own keyword: Danggeun
# ignores `in=` for "맥북 프로" (every region returns the same nationwide list) but
# honours it for "맥북", mixing listings near the pinned neighborhood into the
# results. Set the region to None to skip this search.
DAANGN_NEARBY_REGION = 5810  # 대전 유성구 구성동 (KAIST)
DAANGN_NEARBY_QUERY = "맥북"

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
