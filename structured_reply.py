import json
import logging
import re
from dataclasses import dataclass

logger = logging.getLogger("voiceagent")

STRUCTURED_SYSTEM_APPEND = """
## خروجی ساختاریافته (الزامی)
پاسخ را فقط به صورت JSON معتبر UTF-8 بده، بدون متن اضافه:
{
  "speech": "متن کوتاه و روان برای خواندن با صدا",
  "attachments": []
}

قوانین attachments (اختیاری، حداکثر ۵ مورد):
- type=link → title, url, body(اختیاری) برای مقاله/خبر/سایت
- type=text → title, body برای خلاصه خبر یا توضیح تکمیلی
- type=location → title, latitude, longitude یا place (نام مکان)

چه زمانی attachment بدهی:
- کاربر لینک، مقاله، خبر، خلاصه، نتیجه جستجو، سایت، لوکیشن یا موقعیت خواست
- نتایج جستجوی وب داده شد و مرتبط است
- برای احوالپرسی ساده attachments خالی بگذار

مهم:
- speech نباید شامل URL، ایموجی یا مارک‌داون باشد
- لینک‌ها فقط داخل attachments
- اگر مطمئن نیستی attachments را خالی بگذار
"""


@dataclass
class AssistantReply:
    speech: str
    attachments: list


def build_structured_messages(
    user_text: str,
    tone: str,
    history: list[dict],
    speech_profile,
    chat_id: int | None,
    search_results: list[dict] | None = None,
) -> list[dict]:
    from assistant import TONE_HINTS, build_learning_context
    from language_detect import SpeechProfile, build_adaptation_hint

    tone_hint = TONE_HINTS.get(tone, TONE_HINTS["casual"])
    adaptation = build_adaptation_hint(speech_profile or SpeechProfile("fa", None, "فارسی", "fa"))
    learning = build_learning_context(chat_id) if chat_id is not None else ""
    system = f"{adaptation}\n{tone_hint}\n{STRUCTURED_SYSTEM_APPEND}"
    if learning:
        system = f"{learning}\n\n{system}"

    user_prompt = user_text
    if search_results:
        lines = []
        for item in search_results:
            lines.append(
                f"- {item.get('title', '')}\n"
                f"  URL: {item.get('href', '')}\n"
                f"  {item.get('body', '')[:300]}"
            )
        user_prompt = (
            f"سوال کاربر: {user_text}\n\n"
            f"نتایج جستجوی وب:\n" + "\n".join(lines) + "\n\n"
            "پاسخ صوتی در speech بده. لینک‌ها و خلاصه را در attachments قرار بده."
        )

    messages = [{"role": "system", "content": system}]
    messages.extend(history)
    messages.append({"role": "user", "content": user_prompt})
    return messages


def _extract_json_block(text: str) -> str:
    text = text.strip()
    if text.startswith("{"):
        return text
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match:
        return match.group(1)
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


def parse_structured_reply(raw: str, fallback_speech: str = "") -> AssistantReply:
    from attachments import parse_attachments_payload

    if not raw.strip():
        return AssistantReply(speech=fallback_speech, attachments=[])

    try:
        payload = json.loads(_extract_json_block(raw))
        speech = str(payload.get("speech", "")).strip() or fallback_speech
        attachments = parse_attachments_payload(payload.get("attachments", []))
        return AssistantReply(speech=speech, attachments=attachments)
    except json.JSONDecodeError:
        logger.warning("Structured JSON parse failed, using plain text")
        return AssistantReply(speech=raw.strip() or fallback_speech, attachments=[])
