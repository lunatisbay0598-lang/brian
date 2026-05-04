#!/usr/bin/env python3
"""
小樂語音對話測試工具
按 Enter 開始錄音，再按 Enter 停止，小樂會語音回覆你
"""

import json
import os
import sys
import tempfile
import threading
import time

from groq import Groq
import numpy as np
import scipy.io.wavfile as wav
import sounddevice as sd
import whisper

# ── 設定 ──────────────────────────────────────────────────
SAMPLE_RATE = 16000
CHANNELS = 1
DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
PROMPTS_DIR = os.path.join(os.path.dirname(__file__), "..", "prompts")

# ── 載入知識庫 ─────────────────────────────────────────────
def load_knowledge():
    knowledge = {}
    files = {
        "faq": "faq.json",
        "rooms": "rooms.json",
        "attractions": "attractions.json",
        "coffee": "coffee_menu.json",
    }
    for key, fname in files.items():
        path = os.path.join(DATA_DIR, fname)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                knowledge[key] = json.load(f)
    return knowledge


def load_system_prompt():
    path = os.path.join(PROMPTS_DIR, "system_prompt.md")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            base = f.read()
    else:
        base = "你是小樂，小琉球民宿的 AI 管家，活潑熱情，用繁體中文回覆。"

    knowledge = load_knowledge()
    if knowledge:
        base += "\n\n## 知識庫\n```json\n" + json.dumps(knowledge, ensure_ascii=False, indent=2) + "\n```"
    return base


# ── 錄音 ───────────────────────────────────────────────────
class Recorder:
    def __init__(self):
        self.frames = []
        self.recording = False
        self._stream = None

    def _callback(self, indata, frames, time_info, status):
        if self.recording:
            self.frames.append(indata.copy())

    def start(self):
        self.frames = []
        self.recording = True
        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
            callback=self._callback,
        )
        self._stream.start()

    def stop(self):
        self.recording = False
        if self._stream:
            self._stream.stop()
            self._stream.close()

    def save(self, path):
        if not self.frames:
            return False
        audio = np.concatenate(self.frames, axis=0)
        wav.write(path, SAMPLE_RATE, audio)
        return True


# ── 主程式 ─────────────────────────────────────────────────
def main():
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        print("❌ 請先設定環境變數：export GROQ_API_KEY='your-key'")
        sys.exit(1)

    print("⏳ 載入 Whisper 語音辨識模型（第一次需要下載，請稍候）…")
    whisper_model = whisper.load_model("base")
    print("✅ 模型載入完成！\n")

    client = Groq(api_key=api_key)
    system_prompt = load_system_prompt()
    history = [{"role": "system", "content": system_prompt}]
    recorder = Recorder()

    print("=" * 50)
    print("  🌊 小樂語音測試模式  🌊")
    print("=" * 50)
    print("  按 Enter 開始錄音")
    print("  錄音中按 Enter 停止並送出")
    print("  輸入 q 離開")
    print("=" * 50 + "\n")

    while True:
        cmd = input("▶  按 Enter 開始錄音（q 離開）：").strip().lower()
        if cmd == "q":
            print("掰掰！🌊")
            break

        print("🎙  錄音中⋯⋯（再按 Enter 停止）")
        recorder.start()
        input()
        recorder.stop()

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            tmp_path = f.name

        if not recorder.save(tmp_path):
            print("⚠️  沒有偵測到聲音，請再試一次。\n")
            os.unlink(tmp_path)
            continue

        print("📝 辨識語音中…")
        result = whisper_model.transcribe(tmp_path, language="zh")
        os.unlink(tmp_path)
        text = result["text"].strip()

        if not text:
            print("⚠️  無法辨識，請再說一次。\n")
            continue

        print(f"👤 你說：{text}")
        print("💬 小樂回覆中…\n")

        history.append({"role": "user", "content": text})
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=history,
            max_tokens=512,
        )
        reply = response.choices[0].message.content
        history.append({"role": "assistant", "content": reply})

        print(f"🤖 小樂：{reply}\n")

        # macOS 文字轉語音（強制用 Mac 喇叭輸出）
        safe_reply = reply.replace('"', '').replace("'", "")
        os.system('/opt/homebrew/bin/SwitchAudioSource -s "Mac mini的揚聲器"')
        os.system(f'say -v Meijia "{safe_reply}" -o /tmp/reply.aiff && afplay /tmp/reply.aiff')
        print()


if __name__ == "__main__":
    main()
