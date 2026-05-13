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

HOTEL_ID       = 3994
BASE_URL       = "https://www.owlting.com/booking/v2/admin"
OWLTING_URL    = "https://www.owlting.com/booking/admin/?l=zh_TW&p=order"
COOKIE_FILE    = Path(__file__).parent.parent / "output" / ".owlting_cookies.json"
SNAPSHOT_FILE  = Path(__file__).parent.parent / "output" / "orders_snapshot.json"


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

def fetch_tomorrow_orders(sess: requests.Session) -> tuple[list[dict], list[dict]]:
    """回傳 (明日新入住, 今日+前幾日可能續住的原始訂單)"""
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
    new_checkins = data.get("tomorrow", [])
    past_checkins = data.get("today", []) + data.get("yesterday", [])
    print(f"✅ API 回傳 {len(new_checkins)} 筆明日入住")

    # 補抓 2～7 天前入住（最多 7 晚的續住客）
    for days_ago in range(2, 8):
        ref      = (datetime.now() - timedelta(days=days_ago)).strftime("%Y-%m-%d")
        ref_prev = (datetime.now() - timedelta(days=days_ago + 1)).strftime("%Y-%m-%d")
        try:
            r2 = sess.get(
                f"{BASE_URL}/hotels/{HOTEL_ID}/orders/counter",
                params={"lang": "zh_tw", "during_checkin_date": f"{ref_prev},{ref}"},
                timeout=15,
            )
            if r2.ok:
                past_checkins.extend(r2.json().get("data", {}).get("tomorrow", []))
        except Exception:
            pass

    new_serials = {o.get("order_serial") for o in new_checkins}
    past_checkins = [o for o in past_checkins if o.get("order_serial") not in new_serials]
    return new_checkins, past_checkins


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


def parse_note(order: dict) -> str:
    return order.get("detail", {}).get("note", "").strip()


def parse_addons(order: dict) -> list:
    result = []
    for addon in order.get("items", {}).get("addons", []):
        name = addon.get("name") or addon.get("addon_name", "")
        qty  = addon.get("quantity") or addon.get("qty", "")
        if name:
            result.append(f"{name} × {qty}" if qty else name)
    return result


def _build_order_dict(sess: requests.Session, item: dict, inhouse: bool = False) -> Optional[dict]:
    serial    = item.get("order_serial", "")
    room_type = item.get("order_items", [""])[0] if item.get("order_items") else ""
    guest     = item.get("customer_fullname", "")
    checkout = nights = guests_str = note = ""
    addons: list = []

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
            note       = parse_note(order)
            print(f"   {serial} ✓ 加購 {len(addons)} 項")
        except Exception as e:
            print(f"   {serial} ⚠️ 明細失敗：{e}")

    return {
        "order_no":  serial,
        "room_type": room_type,
        "guest":     guest,
        "checkout":  checkout,
        "nights":    nights,
        "guests":    guests_str,
        "addons":    addons,
        "note":      note,
        "inhouse":   inhouse,
    }


def collect_orders(sess: requests.Session) -> tuple[list[dict], list[dict]]:
    """回傳 (明日新入住, 續住中)"""
    tomorrow     = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    day_after    = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d")

    new_raw, past_raw = fetch_tomorrow_orders(sess)

    new_orders = [_build_order_dict(sess, item) for item in new_raw]

    inhouse_orders = []
    for item in past_raw:
        o = _build_order_dict(sess, item, inhouse=True)
        if o and o.get("checkout", "") >= day_after:  # 退房日在後天以後 = 明晚仍在住
            inhouse_orders.append(o)

    print(f"✅ 明日新入住 {len(new_orders)} 筆，續住 {len(inhouse_orders)} 筆")
    return new_orders, inhouse_orders


# ── 格式化訊息 ─────────────────────────────────────────────

def _format_order_entry(o: dict) -> str:
    nights   = f"{o.get('nights', '?')} 晚"
    checkout = o.get("checkout", "")
    guests   = o.get("guests", "")
    note     = o.get("note", "")
    entry = (
        f"🛏 {o['room_type']}\n"
        f"   {o['guest']}｜{nights}｜退 {checkout}\n"
        f"   {guests}"
    )
    if note:
        entry += f"\n   📝 {note}"
    return entry


def format_messages(new_orders: list[dict], inhouse_orders: list[dict]) -> tuple:
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%m/%d")
    total = len(new_orders) + len(inhouse_orders)

    lines1 = [
        "🌙 月牙灣民宿｜明日入住預報",
        f"📅 {tomorrow}（共 {total} 間）",
        "─────────────────",
    ]

    if new_orders:
        lines1.append(f"✨ 新入住（{len(new_orders)} 筆）")
        for o in new_orders:
            lines1.append(_format_order_entry(o))
            lines1.append("")
    else:
        lines1.append("⚠️ 明日目前尚無新入住訂單！")
        lines1.append("如有空房，請盡快確認是否補訂或調整安排唷 🙏")
        lines1.append("")

    if inhouse_orders:
        lines1.append(f"🔄 續住中（{len(inhouse_orders)} 筆）")
        for o in inhouse_orders:
            lines1.append(_format_order_entry(o))
            lines1.append("")

    lines1.append("─────────────────")

    all_orders = new_orders + inhouse_orders
    lines2 = [
        "🛍 明日入住｜加購套裝清單",
        "─────────────────",
    ]
    has_addons = False
    for o in all_orders:
        if o.get("addons"):
            has_addons = True
            room_no = o["room_type"].split()[0] if o["room_type"] else o["order_no"]
            tag = "🔄" if o.get("inhouse") else "🛏"
            lines2.append(f"{tag} {room_no}｜{o['guest']}")
            for addon in o["addons"]:
                lines2.append(f"   • {addon}")
            lines2.append("")
    if not has_addons:
        lines2.append("明日入住客人均無加購套裝活動")
    lines2.append("─────────────────")

    return "\n".join(lines1), "\n".join(lines2)


# ── 快照與差異比對 ─────────────────────────────────────────

def save_snapshot(orders: list[dict]):
    SNAPSHOT_FILE.parent.mkdir(parents=True, exist_ok=True)
    data = {"date": datetime.now().strftime("%Y-%m-%d"), "orders": orders}
    SNAPSHOT_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_snapshot() -> Optional[list[dict]]:
    if not SNAPSHOT_FILE.exists():
        return None
    try:
        data = json.loads(SNAPSHOT_FILE.read_text(encoding="utf-8"))
        today = datetime.now().strftime("%Y-%m-%d")
        if data.get("date") != today:
            return None
        return data.get("orders", [])
    except Exception:
        return None


def detect_changes(old: list[dict], new: list[dict]) -> list[str]:
    old_map = {o["order_no"]: o for o in old}
    new_map = {o["order_no"]: o for o in new}
    changes = []

    for no, order in new_map.items():
        if no not in old_map:
            changes.append(f"🆕 新增訂單：{order['room_type']}｜{order['guest']}")

    for no, order in old_map.items():
        if no not in new_map:
            changes.append(f"❌ 取消訂單：{order['room_type']}｜{order['guest']}")

    for no in new_map:
        if no in old_map:
            o, n = old_map[no], new_map[no]
            diffs = []
            if o.get("checkout") != n.get("checkout"):
                diffs.append(f"退房日 {o.get('checkout')} → {n.get('checkout')}")
            if o.get("nights") != n.get("nights"):
                diffs.append(f"晚數 {o.get('nights')} → {n.get('nights')}")
            if o.get("guests") != n.get("guests"):
                diffs.append(f"人數變更")
            if sorted(o.get("addons", [])) != sorted(n.get("addons", [])):
                diffs.append(f"加購項目變更")
            if diffs:
                changes.append(f"✏️ 訂單異動：{n['room_type']}｜{n['guest']}（{'、'.join(diffs)}）")

    return changes


def format_change_message(changes: list[str]) -> str:
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%m/%d")
    lines = [
        "🔔 月牙灣民宿｜明日訂單有異動",
        f"📅 {tomorrow}",
        "─────────────────",
    ] + changes + ["─────────────────"]
    return "\n".join(lines)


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

    is_morning = datetime.now().hour < 12

    print("🔍 取得 OwlTing 訂單…")
    try:
        sess = get_session()
        new_orders, inhouse_orders = collect_orders(sess)
    except Exception as e:
        print(f"抓取錯誤：{e}")
        send_line_messages(f"⚠️ 抓取訂單失敗：{e}\n請手動查看後台。", "⚠️ 加購資料無法取得，請手動確認。")
        return

    all_orders = new_orders + inhouse_orders

    if is_morning:
        # 早上：完整報告 + 存快照（只追蹤新入住的異動）
        msg1, msg2 = format_messages(new_orders, inhouse_orders)
        save_snapshot(new_orders)
        print("📤 發送早上完整報告…")
        send_line_messages(msg1, msg2)
    else:
        # 晚上：比對快照，有變動才通知
        old_orders = load_snapshot()
        if old_orders is None:
            msg1, msg2 = format_messages(new_orders, inhouse_orders)
            save_snapshot(new_orders)
            print("📤 無今日快照，發送完整報告…")
            send_line_messages(msg1, msg2)
        else:
            changes = detect_changes(old_orders, new_orders)
            save_snapshot(new_orders)
            if changes:
                change_msg = format_change_message(changes)
                msg1, msg2 = format_messages(new_orders, inhouse_orders)
                print(f"📤 偵測到 {len(changes)} 項變動，發送異動通知…")
                send_line_messages(change_msg, msg1)
            else:
                print("✅ 訂單無變動，略過通知。")


if __name__ == "__main__":
    main()
