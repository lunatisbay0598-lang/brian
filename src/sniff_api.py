#!/usr/bin/env python3
"""
OwlTing API 嗅探工具
執行一次，印出所有登入後的 XHR/fetch 請求，找出可直接呼叫的 API endpoint。
用法：python src/sniff_api.py
"""

import json
import os
from playwright.sync_api import sync_playwright

OWLTING_EMAIL    = os.environ.get("OWLTING_EMAIL", "")
OWLTING_PASSWORD = os.environ.get("OWLTING_PASSWORD", "")
OWLTING_URL      = "https://www.owlting.com/booking/admin/?l=zh_TW&p=order"
DASHBOARD_URL    = "https://www.owlting.com/booking/admin/?l=zh_TW&p=dashboard"

SKIP_PATTERNS = (
    ".js", ".css", ".png", ".jpg", ".svg", ".woff", ".ico",
    "google", "gtag", "analytics", "hotjar", "facebook",
)


def load_env():
    env_path = os.path.join(os.path.dirname(__file__), "..", ".env")
    if os.path.exists(env_path):
        for line in open(env_path, encoding="utf-8"):
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def main():
    load_env()
    email    = os.environ.get("OWLTING_EMAIL", OWLTING_EMAIL)
    password = os.environ.get("OWLTING_PASSWORD", OWLTING_PASSWORD)

    captured = []

    def on_response(response):
        url = response.url
        if any(p in url for p in SKIP_PATTERNS):
            return
        if "owlting.com" not in url:
            return
        ct = response.headers.get("content-type", "")
        if "json" not in ct and "javascript" not in ct:
            return
        try:
            body = response.json()
        except Exception:
            body = None
        captured.append({
            "method":  response.request.method,
            "url":     url,
            "status":  response.status,
            "has_json": body is not None,
            "preview": str(body)[:200] if body else "",
        })

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.on("response", on_response)

        print("🔐 登入中…")
        page.goto(OWLTING_URL)
        page.fill('input[placeholder="Email"]', email)
        page.fill('input[type="password"]', password)
        page.click('button[type="submit"], button')
        page.wait_for_url("**/booking/admin/**", timeout=30000)
        page.wait_for_timeout(3000)

        print("📋 前往 Dashboard → 明日入住…")
        page.goto(DASHBOARD_URL)
        page.wait_for_selector("text=明日入住", timeout=20000)
        page.get_by_text("明日入住", exact=False).first.click()
        page.wait_for_timeout(3000)

        browser.close()

    print(f"\n{'='*60}")
    print(f"共攔截到 {len(captured)} 個 OwlTing API 請求：")
    print(f"{'='*60}\n")

    for i, r in enumerate(captured, 1):
        print(f"[{i}] {r['method']} {r['url']}")
        print(f"    狀態: {r['status']} | JSON: {r['has_json']}")
        if r["preview"]:
            print(f"    預覽: {r['preview'][:150]}")
        print()

    out_path = os.path.join(os.path.dirname(__file__), "..", "output", "api_sniff.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(captured, f, ensure_ascii=False, indent=2)
    print(f"✅ 完整結果已存到 output/api_sniff.json")


if __name__ == "__main__":
    main()
