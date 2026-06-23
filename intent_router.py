"""Route user text to the right handler using lightweight LLM analysis."""

import json
import logging
import re
from dataclasses import dataclass

logger = logging.getLogger("voiceagent")

INTENT_PROMPT = """تو تحلیل‌گر intent برای یک دستیار صوتی فارسی هستی.
متن کاربر را بخوان و فقط JSON معتبر UTF-8 برگردان:

{
  "intent": "reminder_create | reminder_list | reminder_cancel | chat",
  "confidence": 0.0,
  "reminder_message": "",
  "reminder_at_tehran": "",
  "cancel_id": null
}

قوانین intent:
- reminder_create: کاربر می‌خواهد در زمان مشخص یادآوری/پیام/آلارم بگیرد
  مثال: «۱۰ دقیقه دیگه بگو زنگ بزن»، «فردا ساعت ۹ یادم بنداز»، «ساعت هفت و نیم بگو دارو بخور»
- reminder_list: فقط لیست یادآورها را می‌خواهد
- reminder_cancel: لغو یک یا همه یادآور
- chat: سوال، گفتگو، جستجو، تحلیل، یا هر چیز غیر یادآور

reminder_at_tehran: زمان دقیق یادآور به وقت تهران ISO8601 مثل 2026-06-23T07:30:00+03:30
اگر intent=reminder_create نیست، خالی بگذار.
اگر زمان مبهم است confidence را زیر 0.6 بگذار.

cancel_id: فقط برای reminder_cancel، شماره یادآور یا null.

الان در تهران: {now_tehran}
"""


@dataclass(frozen=True)
class RoutedIntent:
    intent: str
    confidence: float
    reminder_message: str
    reminder_at_tehran: str
    cancel_id: int | None


def _extract_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("{"):
        return json.loads(text)
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        return json.loads(match.group(0))
    raise json.JSONDecodeError("no json", text, 0)


def analyze_intent(ai, text: str, *, now_tehran: str) -> RoutedIntent | None:
    """Return routed intent or None if analysis fails."""
    from gapgpt_client import RateLimitError

    prompt = INTENT_PROMPT.format(now_tehran=now_tehran)
    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": text.strip()},
    ]
    try:
        raw = ai.chat_structured(messages)
        payload = _extract_json(raw)
    except (json.JSONDecodeError, KeyError, TypeError, RateLimitError) as exc:
        logger.warning("Intent analysis failed: %s", exc)
        return None
    except Exception:
        logger.exception("Intent analysis error")
        return None

    intent = str(payload.get("intent", "chat")).strip().lower()
    if intent not in ("reminder_create", "reminder_list", "reminder_cancel", "chat"):
        intent = "chat"

    confidence = float(payload.get("confidence", 0.5))
    message = str(payload.get("reminder_message", "")).strip()
    at_tehran = str(payload.get("reminder_at_tehran", "")).strip()
    cancel_raw = payload.get("cancel_id")
    cancel_id = int(cancel_raw) if cancel_raw is not None and str(cancel_raw).isdigit() else None

    return RoutedIntent(
        intent=intent,
        confidence=max(0.0, min(1.0, confidence)),
        reminder_message=message,
        reminder_at_tehran=at_tehran,
        cancel_id=cancel_id,
    )
