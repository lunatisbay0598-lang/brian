#!/usr/bin/env python3
from flask import Flask, request, jsonify
import json

app = Flask(__name__)

@app.route("/callback", methods=["POST"])
def callback():
    body = request.get_json(force=True)
    for event in body.get("events", []):
        uid = event.get("source", {}).get("userId", "")
        name = event.get("source", {}).get("displayName", "")
        msg = event.get("message", {}).get("text", "")
        print(f"\n{'='*40}")
        print(f"✅ User ID: {uid}")
        print(f"   訊息: {msg}")
        print(f"{'='*40}\n", flush=True)
    return jsonify({"status": "ok"})

if __name__ == "__main__":
    print("🚀 伺服器啟動，等待 Brian 傳訊息...")
    app.run(port=5000)
