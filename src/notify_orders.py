#!/usr/bin/env python3
"""
月牙灣民宿 — OwlTing 訂單抓取 + Line 推播
用法：python src/notify_orders.py
"""

import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import requests
from playwright.sync_api import sync_playwright

# ── 設定 ──────────────────────────────────────────────────
OWLTING_EMAIL    = os.environ.get("OWLTING_EMAIL", "")
OWLTING_PASSWORD = os.environ.get("OWLTING_PASSWORD", "")
LINE_TOKEN       = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")
LINE_USER_IDS    = [
    os.environ.get("LINE_USER_ID_BRIAN", ""),
    os.environ.get("LINE_USER_ID_TROY", ""),
]

HOTEL_ID      = 3994
BASE_URL      = "https://www.owlting.com/booking/v2/admin"
OWLTING_URL   = "https://www.owlting.com/booking/admin/?l=zh_TW&p=order"
COOKIE_FILE   = Path(__file__).parent.parent / "output" / ".owlting_cookies.json"


# ── Cookie 快取 ────────────────────────────────────────────

def save_cookies(cookies: list):
    COOKIE_FILE.parent.mkdir(parents=True, exist_ok=True)
    COOKIE_FILE.write_text(json.dumps(cookies, ensure_ascii=False), encoding="utf-8")


def load_cookies() -> Optional[list]:
    if not COOKIE_FILE.exists():
        return None
    try:
        return json.loads(COOKIE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None


# ── 登入（Playwright，只在 cookie 失效時才跑）────────────

def login_and_get_cookies() -> list:
    print("🔐 Cookie 已過期，重新登入 OwlTing…")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context()
        page = ctx.new_page()

        page.goto(OWLTING_URL)
        page.fill('input[placeholder="Email"]', OWLTING_EMAIL)
        page.fill('input[type="password"]', OWLTING_PASSWORD)
        page.click('button[type="submit"], button')
        page.wait_for_url("**/booking/admin/**", timeout=30000)
        page.wait_for_timeout(3000)

        cookies = ctx.cookies()
        browser.close()

    save_cookies(cookies)
    print("✅ 登入成功，Cookie 已快取")
    return cookies


def build_session(cookies: list) -> requests.Session:
    sess = requests.Session()
    sess.headers.update({
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-TW,zh;q=0.9",
        "Referer": "https://www.owlting.com/",
    })
    for c in cookies:
        # requests 需要 domain 不帶前綴點
        domain = c.get("domain", "").lstrip(".")
        sess.cookies.set(c["name"], c["value"], domain=domain)
    # 用 admin token 做 Bearer 認證（比 cookie 更可靠）
    token = next((c["value"] for c in cookies if c["name"] == "owlnest_admin_token"), None)
    if token:
        sess.headers["Authorization"] = f"Bearer {token}"
    return sess


def get_session() -> requests.Session:
    cookies = load_cookies()
    if cookies:
        sess = build_session(cookies)
        r = sess.get(f"{BASE_URL}/me", params={"lang": "zh_tw"}, timeout=10)
        if r.ok and r.json().get("status") == 0:
            return sess

    cookies = login_and_get_cookies()
    return build_session(cookies)


# ── API 呼叫 ───────────────────────────────────────────────

def fetch_tomorrow_orders(sess: requests.Session) -> list[dict]:
    today    = datetime.now().strftime("%Y-%m-%d")
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

    r = sess.get(
        f"{BASE_URL}/hotels/{HOTEL_ID}/orders/counter",
        params={
            "lang": "zh_tw",
            "during_checkin_date": f"{today},{tomorrow}",
        },
        timeout=15,
    )
    r.raise_for_status()
    data = r.json().get("data", {})

    # API 固定回傳 yesterday / today / tomorrow 三組（相對於今日）
    raw_orders = data.get("tomorrow", [])
    print(f"✅ API 回傳 {len(raw_orders)} 筆明日入住")
    return raw_orders


def fetch_order_detail(sess: requests.Session, order_serial: str) -> dict:
    r = sess.get(
        f"{BASE_URL}/hotels/{HOTEL_ID}/orders/{order_serial}",
        params={"lang": "zh_tw"},
        timeout=15,
    )
    if not r.ok:
        return {}
    return r.json().get("data", {}).get("order", {})


# ── 資料整理 ───────────────────────────────────────────────

def parse_guests(order: dict) -> str:
    guests = order.get("detail", {}).get("guests", {})
    adults   = guests.get("adu", 0)
    children = guests.get("chi", 0)
    if children:
        return f"{adults}大{children}小"
    return f"成人 {adults} 人"


def parse_addons(order: dict) -> list:
    result = []
    for addon in order.get("items", {}).get("addons", []):
        name = addon.get("name") or addon.get("addon_name", "")
        qty  = addon.get("quantity") or addon.get("qty", "")
        if name:
            result.append(f"{name} × {qty}" if qty else name)
    return result


def collect_orders(sess: requests.Session) -> list[dict]:
    raw = fetch_tomorrow_orders(sess)
    orders = []
    for item in raw:
        serial    = item.get("order_serial", "")
        # order_items 格式如 ["103 覓辰-四人房"]，取第一筆
        room_type = item.get("order_items", [""])[0] if item.get("order_items") else ""
        guest     = item.get("customer_fullname", "")

        checkout   = ""
        nights     = ""
        guests_str = ""
        addons     = []

        if serial:
            try:
                order      = fetch_order_detail(sess, serial)
                detail     = order.get("detail", {})
                checkin    = detail.get("sdate", "")
                checkout   = detail.get("edate", "")
                if checkin and checkout:
                    delta  = datetime.strptime(checkout, "%Y-%m-%d") - datetime.strptime(checkin, "%Y-%m-%d")
                    nights = str(delta.days)
                guests_str = parse_guests(order)
                addons     = parse_addons(order)
                print(f"   {serial} ✓ 加購 {len(addons)} 項")
            except Exception as e:
                print(f"   {serial} ⚠️ 明細失敗：{e}")

        orders.append({
            "order_no":  serial,
            "room_type": room_type,
            "guest":     guest,
            "checkout":  checkout,
            "nights":    nights,
            "guests":    guests_str,
            "addons":    addons,
        })
    return orders


# ── 格式化訊息 ─────────────────────────────────────────────

def format_messages(orders: list[dict]) -> tuple:
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%m/%d")

    lines1 = [
        "🌙 月牙灣民宿｜明日入住預報",
        f"📅 {tomorrow}（共 {len(orders)} 筆）",
        "─────────────────",
    ]
    if orders:
        for o in orders:
            nights   = f"{o.get('nights', '?')} 晚"
            checkout = o.get("checkout", "")
            guests   = o.get("guests", "")
            lines1.append(
                f"🛏 {o['room_type']}\n"
                f"   {o['guest']}｜{nights}｜退 {checkout}\n"
                f"   {guests}"
            )
            lines1.append("")
    else:
        lines1.append("⚠️ 明日目前尚無入住訂單！")
        lines1.append("如有空房，請盡快確認是否補訂或調整安排唷 🙏")
    lines1.append("─────────────────")

    lines2 = [
        "🛍 明日入住｜加購套裝清單",
        "─────────────────",
    ]
    has_addons = False
    for o in orders:
        if o.get("addons"):
            has_addons = True
            room_no = o["room_type"].split()[0] if o["room_type"] else o["order_no"]
            lines2.append(f"🛏 {room_no}｜{o['guest']}")
            for addon in o["addons"]:
                lines2.append(f"   • {addon}")
            lines2.append("")
    if not has_addons:
        lines2.append("明日入住客人均無加購套裝活動")
    lines2.append("─────────────────")

    return "\n".join(lines1), "\n".join(lines2)


# ── LINE 推播 ──────────────────────────────────────────────

def send_line_messages(msg1: str, msg2: str):
    recipients = [uid for uid in LINE_USER_IDS if uid]
    if not recipients:
        print("❌ 找不到 LINE_USER_ID_BRIAN 或 LINE_USER_ID_TROY")
        return
    resp = requests.post(
        "https://api.line.me/v2/bot/message/multicast",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {LINE_TOKEN}",
        },
        json={"to": recipients, "messages": [
            {"type": "text", "text": msg1},
            {"type": "text", "text": msg2},
        ]},
        timeout=15,
    )
    if resp.ok:
        print(f"✅ LINE 訊息已發送給 {len(recipients)} 人（2 則）")
    else:
        print(f"❌ LINE 發送失敗：{resp.text}")


# ── 主程式 ─────────────────────────────────────────────────

def load_env():
    env_path = Path(__file__).parent.parent / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def main():
    load_env()

    global LINE_TOKEN, LINE_USER_IDS, OWLTING_EMAIL, OWLTING_PASSWORD
    LINE_TOKEN       = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", LINE_TOKEN)
    LINE_USER_IDS[0] = os.environ.get("LINE_USER_ID_BRIAN", LINE_USER_IDS[0])
    LINE_USER_IDS[1] = os.environ.get("LINE_USER_ID_TROY", LINE_USER_IDS[1])
    OWLTING_EMAIL    = os.environ.get("OWLTING_EMAIL", OWLTING_EMAIL)
    OWLTING_PASSWORD = os.environ.get("OWLTING_PASSWORD", OWLTING_PASSWORD)

    if not LINE_TOKEN or not any(LINE_USER_IDS):
        print("❌ 請設定 LINE_CHANNEL_ACCESS_TOKEN 和 LINE_USER_ID_BRIAN / LINE_USER_ID_TROY")
        sys.exit(1)

    print("🔍 取得 OwlTing 訂單…")
    try:
        sess   = get_session()
        orders = collect_orders(sess)
        msg1, msg2 = format_messages(orders)
    except Exception as e:
        msg1 = f"⚠️ 抓取訂單失敗：{e}\n請手動查看後台。"
        msg2 = ""
        print(f"抓取錯誤：{e}")

    print("📤 發送 LINE 通知…")
    if msg2:
        send_line_messages(msg1, msg2)
    else:
        send_line_messages(msg1, "⚠️ 加購資料無法取得，請手動確認。")


if __name__ == "__main__":
    main()
