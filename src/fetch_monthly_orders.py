#!/usr/bin/env python3
"""
月牙灣民宿 — 抓取未來兩個月訂單清單
用法：python src/fetch_monthly_orders.py
輸出：output/monthly_orders.json + 終端機摘要
"""

import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright

# ── 設定 ──────────────────────────────────────────────────────
OWLTING_EMAIL    = os.environ.get("OWLTING_EMAIL", "")
OWLTING_PASSWORD = os.environ.get("OWLTING_PASSWORD", "")

HOTEL_ID    = 3994
BASE_URL    = "https://www.owlting.com/booking/v2/admin"
OWLTING_URL = "https://www.owlting.com/booking/admin/?l=zh_TW&p=order"
COOKIE_FILE = Path(__file__).parent.parent / "output" / ".owlting_cookies.json"
OUTPUT_FILE = Path(__file__).parent.parent / "output" / "monthly_orders.json"

DAYS_AHEAD = 60


# ── Cookie 快取（與 notify_orders.py 共用同一份 cookie）──────

def save_cookies(cookies: list):
    COOKIE_FILE.parent.mkdir(parents=True, exist_ok=True)
    COOKIE_FILE.write_text(json.dumps(cookies, ensure_ascii=False), encoding="utf-8")


def load_cookies():
    if not COOKIE_FILE.exists():
        return None
    try:
        return json.loads(COOKIE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None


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
        domain = c.get("domain", "").lstrip(".")
        sess.cookies.set(c["name"], c["value"], domain=domain)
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


# ── 抓取單日訂單 ───────────────────────────────────────────────

def fetch_orders_for_date(sess: requests.Session, target_date: datetime) -> list[dict]:
    """抓取指定日期入住的訂單（以 counter API 的 tomorrow 欄位取得）"""
    prev = (target_date - timedelta(days=1)).strftime("%Y-%m-%d")
    curr = target_date.strftime("%Y-%m-%d")

    r = sess.get(
        f"{BASE_URL}/hotels/{HOTEL_ID}/orders/counter",
        params={
            "lang": "zh_tw",
            "during_checkin_date": f"{prev},{curr}",
        },
        timeout=15,
    )
    r.raise_for_status()
    data = r.json().get("data", {})
    return data.get("tomorrow", [])


def fetch_order_detail(sess: requests.Session, order_serial: str) -> dict:
    r = sess.get(
        f"{BASE_URL}/hotels/{HOTEL_ID}/orders/{order_serial}",
        params={"lang": "zh_tw"},
        timeout=15,
    )
    if not r.ok:
        return {}
    return r.json().get("data", {}).get("order", {})


def parse_guests(order: dict) -> str:
    guests   = order.get("detail", {}).get("guests", {})
    adults   = int(guests.get("adult") or guests.get("adu") or 0)
    children = int(guests.get("children") or guests.get("chi") or 0)
    infant   = int(guests.get("infant") or guests.get("inf") or 0)
    parts = [f"成人 {adults} 人"]
    if children:
        parts.append(f"小孩 {children} 人")
    if infant:
        parts.append(f"嬰兒 {infant} 人")
    return "｜".join(parts)


def parse_addons(order: dict) -> list:
    result = []
    for addon in order.get("items", {}).get("addons", []):
        name = addon.get("name") or addon.get("addon_name", "")
        qty  = addon.get("quantity") or addon.get("qty", "")
        if name:
            result.append(f"{name} × {qty}" if qty else name)
    return result


# ── 主程式 ─────────────────────────────────────────────────────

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

    global OWLTING_EMAIL, OWLTING_PASSWORD
    OWLTING_EMAIL    = os.environ.get("OWLTING_EMAIL", OWLTING_EMAIL)
    OWLTING_PASSWORD = os.environ.get("OWLTING_PASSWORD", OWLTING_PASSWORD)

    today = datetime.now()
    dates = [today + timedelta(days=i) for i in range(1, DAYS_AHEAD + 1)]

    print(f"📅 抓取 {dates[0].strftime('%Y-%m-%d')} ～ {dates[-1].strftime('%Y-%m-%d')} 共 {DAYS_AHEAD} 天的訂單…\n")

    sess = get_session()

    all_days = []
    total_orders = 0

    for i, target in enumerate(dates, 1):
        date_str = target.strftime("%Y-%m-%d")
        try:
            raw = fetch_orders_for_date(sess, target)
        except Exception as e:
            print(f"  ⚠️  {date_str} 抓取失敗：{e}")
            continue

        day_orders = []
        for item in raw:
            serial    = item.get("order_serial", "")
            room_type = item.get("order_items", [""])[0] if item.get("order_items") else ""
            guest     = item.get("customer_fullname", "")
            checkout  = ""
            nights    = ""
            guests_str = ""
            addons    = []

            if serial:
                try:
                    detail     = fetch_order_detail(sess, serial)
                    d          = detail.get("detail", {})
                    checkin_d  = d.get("sdate", "")
                    checkout   = d.get("edate", "")
                    if checkin_d and checkout:
                        delta  = datetime.strptime(checkout, "%Y-%m-%d") - datetime.strptime(checkin_d, "%Y-%m-%d")
                        nights = str(delta.days)
                    guests_str = parse_guests(detail)
                    addons     = parse_addons(detail)
                except Exception:
                    pass

            day_orders.append({
                "order_no":  serial,
                "room_type": room_type,
                "guest":     guest,
                "checkout":  checkout,
                "nights":    nights,
                "guests":    guests_str,
                "addons":    addons,
            })

        count = len(day_orders)
        total_orders += count
        all_days.append({"date": date_str, "orders": day_orders})

        if count:
            print(f"  ✅ {date_str} — {count} 筆入住")
        else:
            print(f"  ·  {date_str} — 無訂單")

    # 存檔
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(
        json.dumps(all_days, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # 摘要
    booked_days = [d for d in all_days if d["orders"]]
    print(f"\n{'='*50}")
    print(f"📊 未來 {DAYS_AHEAD} 天共 {total_orders} 筆訂單，{len(booked_days)} 天有入住")
    print(f"💾 完整資料已存到：{OUTPUT_FILE}")
    print(f"{'='*50}\n")

    if booked_days:
        print("📋 有訂單日期一覽：")
        for d in booked_days:
            rooms = "、".join(o["room_type"] for o in d["orders"] if o["room_type"])
            print(f"  {d['date']}  →  {len(d['orders'])} 筆  [{rooms}]")


if __name__ == "__main__":
    main()
