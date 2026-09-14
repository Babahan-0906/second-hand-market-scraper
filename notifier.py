import subprocess
import requests
import urllib.parse
import html
import config

import threading
import webbrowser

def handle_desktop_notification_action(title, body, url):
    """Runs notify-send in foreground, waits for user action, and opens URL if clicked."""
    proc = None
    try:
        # Spawn notify-send with action
        proc = subprocess.Popen(
            ["notify-send", "-A", "open=Open Listing", "-u", "normal", "-t", "30000", title, body],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        # Wait for user response, but enforce a hard python-side timeout of 35 seconds
        stdout, stderr = proc.communicate(timeout=35)
        if stdout and "open" in stdout:
            webbrowser.open(url)
    except subprocess.TimeoutExpired:
        print("[Notifier] Notification action timed out. Terminating notify-send.")
        if proc:
            proc.kill()
    except Exception as e:
        print(f"[Notifier] Error in desktop notification action handler: {e}")

def send_desktop_notification(title, body, url=None):
    """Sends a local Linux desktop notification using notify-send."""
    if not config.ENABLE_DESKTOP:
        return
        
    if url:
        # Run in a background thread to prevent blocking the main scraping process
        t = threading.Thread(target=handle_desktop_notification_action, args=(title, body, url))
        t.daemon = False
        t.start()
        print("[Notifier] Sent clickable desktop notification in background.")
    else:
        try:
            # Fallback to standard non-blocking/non-action run if no URL
            subprocess.run(
                ["notify-send", "-u", "normal", "-t", "10000", title, body],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )
            print("[Notifier] Sent static desktop notification successfully.")
        except Exception as e:
            print(f"[Notifier] Error sending desktop notification: {e}")

def send_telegram_notification(title, body, url=None):
    """Sends a notification message to the configured Telegram chat."""
    if not config.ENABLE_TELEGRAM:
        return
        
    token = config.TELEGRAM_BOT_TOKEN
    chat_id = config.TELEGRAM_CHAT_ID
    
    if not token or not chat_id:
        print("[Notifier] Telegram enabled but token or chat_id is missing.")
        return
        
    # Construct message in HTML format
    message_text = f"<b>{title}</b>\n\n{body}"
    if url:
        message_text += f"\n\n<a href='{html.escape(url, quote=True)}'>👉 매물 보러가기</a>"
        
    url_endpoint = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": message_text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False
    }
    
    try:
        res = requests.post(url_endpoint, json=payload, timeout=10)
        if res.status_code == 200:
            print("[Notifier] Sent Telegram message successfully.")
        else:
            print(f"[Notifier] Telegram message failed with status {res.status_code}: {res.text}")
    except Exception as e:
        print(f"[Notifier] Error sending Telegram message: {e}")

def notify_match(item):
    """Sends both desktop and Telegram notifications for a matching item."""
    platform = item.get("platform", "알수없음")
    title = f"[{platform}] 새로운 맥북 프로 매물 발견!"
    
    # Formatted price
    price_val = item.get('price', 0)
    formatted_price = f"{price_val:,}원"
    
    # Telegram parses this as HTML, so a "&" or "<" in a seller's title would
    # otherwise fail the whole send with a 400.
    body = (
        f"<b>제목</b>: {html.escape(str(item.get('title', '')))}\n"
        f"<b>가격</b>: {formatted_price}\n"
        f"<b>위치</b>: {html.escape(str(item.get('location') or '미등록'))}"
    )
    
    # Plain text version for desktop notification
    plain_body = (
        f"{item.get('title')}\n"
        f"가격: {formatted_price}\n"
        f"위치: {item.get('location', '미등록')}\n"
        f"링크: {item.get('url')}"
    )
    
    # Send desktop notification
    send_desktop_notification(f"[{platform}] 맥북 매물!", plain_body, item.get("url"))
    
    # Send Telegram notification
    send_telegram_notification(title, body, item.get("url"))

if __name__ == "__main__":
    # Test notifier
    print("Testing notifier...")
    test_item = {
        "platform": "Bunjang",
        "title": "맥북 프로 14인치 M1 Pro 32GB 512GB",
        "price": 1750000,
        "location": "서울 강남구",
        "url": "https://m.bunjang.co.kr/products/12345"
    }
    notify_match(test_item)
