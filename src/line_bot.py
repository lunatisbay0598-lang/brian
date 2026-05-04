#!/usr/bin/env python3
"""
小樂 LINE Bot — 支援文字＋語音輸入，回覆文字＋語音
環境變數：
  GOOGLE_AI_API_KEY
  LINE_CHANNEL_SECRET
  LINE_CHANNEL_ACCESS_TOKEN
  OPENAI_API_KEY          語音輸出用（選填，未設則只回文字）
  PUBLIC_BASE_URL         語音檔公開 URL 前綴（選填，如 https://your.domain）
"""

import json
import os
import tempfile
from typing import Optional

from flask import Flask, abort, request, send_from_directory
from google import genai
from google.genai import types
from linebot.v3 import WebhookHandler
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.messaging import (
    ApiClient,
    AudioMessage,
    Configuration,
    MessagingApi,
    MessagingApiBlob,
    ReplyMessageRequest,
    TextMessage,
)
from linebot.v3.webhooks import AudioMessageContent, MessageEvent, TextMessageContent

# ── 設定 ──────────────────────────────────────────────────
LINE_CHANNEL_SECRET = os.environ.get("LINE_CHANNEL_SECRET", "")
LINE_CHANNEL_ACCESS_TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")
GOOGLE_AI_API_KEY = os.environ.get("GOOGLE_AI_API_KEY", "")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")

ALLOWED_USER_IDS = {
    os.environ.get("LINE_USER_ID_BRIAN", ""),
    os.environ.get("LINE_USER_ID_TROY", ""),
} - {""}  # 移除空字串，避免空白 ID 通過

DATA_DIR    = os.path.join(os.path.dirname(__file__), "..", "data")
PROMPTS_DIR = os.path.join(os.path.dirname(__file__), "..", "prompts")
ENABLE_VOICE = os.environ.get("ENABLE_VOICE", "false").lower() == "true"
AUDIO_DIR    = "/tmp/xiaole_audio"
os.makedirs(AUDIO_DIR, exist_ok=True)

if ENABLE_VOICE:
    import whisper
    print("⏳ 載入 Whisper 模型…", flush=True)
    _whisper = whisper.load_model("base")
    print("✅ Whisper 就緒", flush=True)
else:
    _whisper = None
    print("ℹ️  語音功能已停用（ENABLE_VOICE=false）", flush=True)

app = Flask(__name__)
handler = WebhookHandler(LINE_CHANNEL_SECRET)
configuration = Configuration(access_token=LINE_CHANNEL_ACCESS_TOKEN)
gemini = genai.Client(api_key=GOOGLE_AI_API_KEY)

# 每位使用者的對話歷史（user_id → list[Content]）
chat_history: dict[str, list] = {}


# ── 載入知識庫 ─────────────────────────────────────────────
def load_system_prompt() -> str:
    path = os.path.join(PROMPTS_DIR, "system_prompt.md")
    base = open(path, encoding="utf-8").read() if os.path.exists(path) else "你是小樂，小琉球民宿的 AI 管家。"

    files = {"faq": "faq.json", "rooms": "rooms.json",
             "attractions": "attractions.json", "coffee": "coffee_menu.json"}
    knowledge = {}
    for key, fname in files.items():
        p = os.path.join(DATA_DIR, fname)
        if os.path.exists(p):
            knowledge[key] = json.load(open(p, encoding="utf-8"))

    if knowledge:
        base += "\n\n## 知識庫\n```json\n" + json.dumps(knowledge, ensure_ascii=False, indent=2) + "\n```"
    return base


SYSTEM_PROMPT = load_system_prompt()

# ── Whisper STT ────────────────────────────────────────────
def transcribe(audio_bytes: bytes) -> str:
    if _whisper is None:
        return ""
    with tempfile.NamedTemporaryFile(suffix=".m4a", delete=False) as f:
        f.write(audio_bytes)
        tmp = f.name
    try:
        return _whisper.transcribe(tmp, language="zh")["text"].strip()
    finally:
        os.unlink(tmp)


# ── OpenAI TTS ─────────────────────────────────────────────
def text_to_speech(text: str) -> Optional[str]:
    if not OPENAI_API_KEY:
        return None
    try:
        import openai
        client = openai.OpenAI(api_key=OPENAI_API_KEY)
        resp = client.audio.speech.create(
            model="tts-1",
            voice="nova",
            input=text,
            response_format="mp3",
        )
        out = tempfile.NamedTemporaryFile(
            suffix=".mp3", delete=False, dir=AUDIO_DIR)
        out.write(resp.content)
        out.close()
        return out.name
    except Exception as e:
        print(f"[TTS 錯誤] {e}", flush=True)
        return None


# ── 取得 Gemini 回覆 ───────────────────────────────────────
def get_reply(user_id: str, text: str) -> str:
    history = chat_history.setdefault(user_id, [])
    history.append(types.Content(role="user", parts=[types.Part(text=text)]))
    if len(history) > 20:
        history[:] = history[-20:]

    resp = gemini.models.generate_content(
        model="gemini-2.0-flash",
        contents=history,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            max_output_tokens=512,
        ),
    )
    reply = resp.text
    history.append(types.Content(role="model", parts=[types.Part(text=reply)]))
    return reply


# ── 回覆 LINE ──────────────────────────────────────────────
def send_reply(reply_token: str, reply_text: str):
    messages = [TextMessage(text=reply_text)]

    if PUBLIC_BASE_URL:
        audio_path = text_to_speech(reply_text)
        if audio_path:
            fname = os.path.basename(audio_path)
            audio_url = f"{PUBLIC_BASE_URL}/audio/{fname}"
            duration_ms = max(1000, len(reply_text) * 150)
            messages.append(AudioMessage(
                original_content_url=audio_url,
                duration=duration_ms,
            ))

    with ApiClient(configuration) as api_client:
        MessagingApi(api_client).reply_message(
            ReplyMessageRequest(reply_token=reply_token, messages=messages)
        )


# ── 靜態語音檔路由（本機測試用）──────────────────────────────
@app.route("/audio/<filename>")
def serve_audio(filename: str):
    return send_from_directory(AUDIO_DIR, filename)


# ── Webhook 進入點 ─────────────────────────────────────────
@app.route("/callback", methods=["POST"])
def callback():
    signature = request.headers.get("X-Line-Signature", "")
    body = request.get_data(as_text=True)
    try:
        handler.handle(body, signature)
    except InvalidSignatureError:
        abort(400)
    return "OK"


@handler.add(MessageEvent, message=TextMessageContent)
def handle_text(event: MessageEvent):
    user_id = event.source.user_id
    if user_id not in ALLOWED_USER_IDS:
        return
    reply = get_reply(user_id, event.message.text.strip())
    send_reply(event.reply_token, reply)


@handler.add(MessageEvent, message=AudioMessageContent)
def handle_audio(event: MessageEvent):
    user_id = event.source.user_id
    if user_id not in ALLOWED_USER_IDS:
        return
    if _whisper is None:
        send_reply(event.reply_token, "嘿嘿，目前語音功能暫未開放，用文字傳給我就好囉！😊")
        return

    with ApiClient(configuration) as api_client:
        audio_bytes = MessagingApiBlob(api_client).get_message_content(
            event.message.id
        )

    text = transcribe(audio_bytes)
    if not text:
        send_reply(event.reply_token, "嘿嘿，我沒聽清楚耶，再說一次好嗎？🙌")
        return

    print(f"[STT] {user_id}: {text}", flush=True)
    reply = get_reply(user_id, text)
    send_reply(event.reply_token, reply)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
