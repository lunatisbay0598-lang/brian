#!/bin/bash
# crontab 包裝腳本 — 設定正確環境後執行 notify_orders.py
export PATH="/Users/brian8791/Library/Python/3.9/bin:/usr/local/bin:/usr/bin:/bin"
cd /Users/brian8791/Downloads/Hostel
/usr/bin/python3 src/notify_orders.py >> /tmp/notify_orders.log 2>&1
