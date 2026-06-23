# Voice Agent

دستیار صوتی هوشمند برای [بله](https://bale.ai) — ویس می‌گیرید، ویس جواب می‌گیرید.

## قابلیت‌ها

- **پاسخ صوتی** — STT (Whisper) → GPT → TTS (Edge)
- **جستجوی وب** — برای اخبار، قیمت، سوالات factual
- **یادآور هوشمند** — تشخیص intent با LLM + پارسر فارسی (Tehran TZ)
- **یادگیری از بازخورد** — 👍/👎 و اصلاح پاسخ در SQLite
- **Inline menu** — ناوبری شیشه‌ای زیر پیام

## نصب

```bash
git clone https://github.com/shahrokhpix/voiceagent.git
cd voiceagent
pip install -r requirements.txt
cp .env.example .env
# کلیدهای BALE_BOT_TOKEN و GAPGPT_API_KEY را در .env بگذارید
python3 bot.py
```

## systemd

```bash
sudo cp voiceagent.service /etc/systemd/system/  # یا از نمونه زیر
sudo systemctl enable --now voiceagent
```

## معماری ساده

```
ویس/متن → intent_router (یادآور؟) → reminders | reply_with_voice
                ↓
         Whisper STT → GPT (+ web search) → Edge TTS → sendVoice
```

## متغیرهای محیطی

| متغیر | توضیح |
|--------|--------|
| `BALE_BOT_TOKEN` | توکن بازوی بله |
| `GAPGPT_API_KEY` | کلید GapGPT |
| `GAPGPT_CHAT_MODEL` | مدل چت (پیشنهاد: `gpt-4o`) |
| `SKIP_GAPGPT_TTS` | `true` = مستقیم Edge TTS |
| `DATABASE_PATH` | مسیر SQLite |

## لایسنس

MIT
