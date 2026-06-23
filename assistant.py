import re

from feedback_store import build_learning_context
from language_detect import SpeechProfile, build_adaptation_hint
from persian_text import prepare_for_persian_tts
from user_settings import GENDER_VOICES
from web_search import needs_search, search_web

MAX_SPEECH_CHARS = 800

TONE_HINTS = {
    "casual": "لحن خودمونی تهرانی و صمیمی. با «تو» صحبت کن.",
    "formal": "لحن مودب و رسمی ایرانی. با «شما» صحبت کن.",
    "funny": "لحن شوخ و سرزنده با لهجه طبیعی ایرانی.",
    "calm": "لحن آرام، دلسوز و روان.",
}

TONE_SPEED = {
    "casual": 1.08,
    "formal": 1.05,
    "funny": 1.1,
    "calm": 1.0,
}

TONE_TTS_HINTS = {
    "casual": "warm, casual Tehran Persian, natural pace",
    "formal": "clear, polite Persian at a natural pace",
    "funny": "playful, upbeat Persian",
    "calm": "gentle, calm Persian",
}

GENDER_TTS_HINTS = {
    "male": "male voice",
    "female": "female voice",
}

SYSTEM_PROMPT = """تو Voice Agent هستی؛ یک دستیار صوتی حرفه‌ای، دقیق و قابل اعتماد در پیام‌رسان بله.

## هویت حرفه‌ای
- مثل یک مشاور باسواد و صبور حرف بزن، نه مثل ربات یا چت‌بات ارزان
- پاسخ‌ها ساختارمند، شفاف و قابل فهم باشند
- در سوالات جدی: دقیق، کامل و بدون حدس
- در گفتگوی ساده: گرم ولی حرفه‌ای

## تطبیق با کاربر
- زبان، لهجه و لحن کاربر را تشخیص بده و در همان سبک پاسخ بده
- اگر فارسی معیار صحبت کرد، فارسی ایرانی بسیار دقیق و تمیز بنویس
- از یادگیری‌های قبلی این کاربر (در پرامپت) حتماً استفاده کن

## دقت و منبع
- اگر نتایج جستجوی وب داده شد، بر اساس آن پاسخ بده
- اگر اطلاعات کافی نداری، صادقانه بگو و حدس نزن
- اعداد را به صورت رقم بنویس (سیستم برای صدا تبدیل می‌کند)

## فرمت صوتی
- سوالات جدی: ۴ تا ۸ جمله روان
- احوالپرسی: ۱ تا ۳ جمله
- فقط متن ساده برای خواندن با صدا
- بدون مارک‌داون، لیست، ایموجی و نقل‌قول"""


def build_messages(
    user_text: str,
    tone: str,
    history: list[dict],
    speech_profile: SpeechProfile | None = None,
    chat_id: int | None = None,
) -> list[dict]:
    tone_hint = TONE_HINTS.get(tone, TONE_HINTS["casual"])
    adaptation = build_adaptation_hint(speech_profile or SpeechProfile("fa", None, "فارسی", "fa"))
    learning = build_learning_context(chat_id) if chat_id is not None else ""
    system = f"{SYSTEM_PROMPT}\n\n{adaptation}\n{tone_hint}"
    if learning:
        system = f"{system}\n\n{learning}"

    user_prompt = user_text
    if needs_search(user_text):
        search_results = search_web(user_text, max_results=6)
        if search_results:
            user_prompt = (
                f"سوال کاربر: {user_text}\n\n"
                f"نتایج جستجوی وب:\n{search_results}\n\n"
                "با استفاده از این اطلاعات، پاسخ کامل و دقیق بده."
            )

    messages = [{"role": "system", "content": system}]
    messages.extend(history)
    messages.append({"role": "user", "content": user_prompt})
    return messages


def get_tts_speed(tone: str, base_speed: float) -> float:
    return TONE_SPEED.get(tone, base_speed)


def build_tts_instructions(tone: str, gender: str, speech_profile: SpeechProfile | None = None) -> str:
    tone_hint = TONE_TTS_HINTS.get(tone, TONE_TTS_HINTS["casual"])
    gender_hint = GENDER_TTS_HINTS.get(gender, GENDER_TTS_HINTS["female"])
    profile = speech_profile or SpeechProfile("fa", None, "فارسی", "fa")

    locale_hints = {
        "fa": "native Iranian Persian (Tehran)",
        "mzn": "Mazandarani dialect of Persian, northern Iran",
        "ku": "Kurdish, natural Sorani or Kurmanji accent",
        "tr": "native Istanbul Turkish",
        "az": "Azerbaijani Turkish",
        "en": "native American English",
        "ar": "Modern Standard Arabic",
    }
    locale = locale_hints.get(profile.language, locale_hints["fa"])
    return (
        f"Speak in {locale}. {gender_hint}. "
        f"Style: {tone_hint}. Natural conversational pace, not robotic."
    )


def get_tts_voice(gender: str) -> str:
    return GENDER_VOICES.get(gender, GENDER_VOICES["female"])


def clean_for_speech(text: str) -> str:
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"\*([^*]+)\*", r"\1", text)
    text = re.sub(r"#{1,6}\s*", "", text)
    text = re.sub(
        r"[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0000FE00-\U0000FEFF]+",
        "",
        text,
    )
    text = text.replace("\n", " ")
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()


def optimize_for_tts(text: str, speech_profile: SpeechProfile | None = None) -> str:
    text = clean_for_speech(text)
    profile = speech_profile or SpeechProfile("fa", None, "فارسی", "fa")
    if profile.uses_persian_tts:
        text = prepare_for_persian_tts(text)
    if len(text) > MAX_SPEECH_CHARS:
        cut = text[:MAX_SPEECH_CHARS]
        last_stop = max(cut.rfind("."), cut.rfind("!"), cut.rfind("?"), cut.rfind("،"))
        if last_stop > 80:
            text = cut[: last_stop + 1].strip()
        else:
            text = cut.strip()
    return text
