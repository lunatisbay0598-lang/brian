# 小樂 LINE Bot 啟動說明

## 第一步：安裝套件

```bash
pip install flask "line-bot-sdk>=3" anthropic openai-whisper openai sounddevice scipy numpy
```

## 第二步：取得 LINE Bot 金鑰

1. 前往 [LINE Developers Console](https://developers.line.biz/)
2. 建立 Provider → 建立 **Messaging API** Channel
3. 複製 **Channel Secret** 和 **Channel Access Token**

## 第三步：設定環境變數

```bash
export LINE_CHANNEL_SECRET="你的_channel_secret"
export LINE_CHANNEL_ACCESS_TOKEN="你的_access_token"
export ANTHROPIC_API_KEY="你的_anthropic_key"

# 語音輸出（選填）
export OPENAI_API_KEY="你的_openai_key"
export PUBLIC_BASE_URL="https://xxxx.ngrok.io"   # 語音檔需要公開 URL
```

> 沒有設定 `OPENAI_API_KEY` 時，小樂只回文字，不附語音。

## 第四步：啟動伺服器

```bash
python src/line_bot.py
```

## 第五步：讓 LINE 連到你的電腦（本機測試用）

安裝 [ngrok](https://ngrok.com/)，開一個公開網址：

```bash
ngrok http 5000
```

複製 ngrok 給你的網址（例如 `https://xxxx.ngrok.io`），
貼到 LINE Developers Console → Messaging API → **Webhook URL**：

```
https://xxxx.ngrok.io/callback
```

打開 **Use webhook** 開關，按 **Verify** 測試連線。

## 第六步：部署到正式主機（選擇一種）

| 平台 | 免費方案 | 難度 |
|------|---------|------|
| [Render](https://render.com) | ✅ | 簡單 |
| [Railway](https://railway.app) | ✅（有限額） | 簡單 |
| [Fly.io](https://fly.io) | ✅ | 中等 |

正式部署後，把 ngrok 網址換成正式主機網址即可。
