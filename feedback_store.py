import re

import db

MAX_NOTES = db.MAX_NOTES
MAX_LIKES = db.MAX_LIKES
MAX_DISLIKES = db.MAX_DISLIKES
MAX_CORRECTIONS = db.MAX_CORRECTIONS

QUICK_POSITIVE = (
    "خوب بود",
    "عالی",
    "عالیه",
    "ممنون",
    "مرسی",
    "درست گفتی",
    "آفرین",
    "👍",
    "👌",
    "ممنونم",
    "خوبه",
)

QUICK_NEGATIVE = (
    "بد بود",
    "بده",
    "اشتباه",
    "اشتباهه",
    "غلط",
    "غلطه",
    "نفهمیدی",
    "نفهمید",
    "بدرد نخور",
    "👎",
    "خوب نبود",
    "قابل قبول نیست",
)

CORRECTION_PREFIXES = (
    "نه",
    "منظورم",
    "باید می‌گفتی",
    "باید بگی",
    "اینطوری بگو",
    "بهتره بگی",
    "درستش اینه",
    "اصلاح",
    "اشتباه گفتی",
)


def save_last_turn(chat_id: int, user_text: str, assistant_text: str) -> None:
    db.save_last_turn(chat_id, user_text, assistant_text)


def get_last_turn(chat_id: int) -> dict | None:
    return db.get_last_turn(chat_id)


def is_awaiting_correction(chat_id: int) -> bool:
    row = db.get_user_row(chat_id)
    return bool(row["awaiting_correction"])


def set_awaiting_correction(chat_id: int, value: bool) -> None:
    db.update_user(chat_id, awaiting_correction=int(value))


def record_positive(chat_id: int, reason: str = "") -> bool:
    return db.record_positive(chat_id, reason)


def record_negative(chat_id: int, reason: str = "") -> bool:
    return db.record_negative(chat_id, reason)


def record_correction(chat_id: int, correction_text: str) -> bool:
    return db.record_correction(chat_id, correction_text)


def detect_text_feedback(text: str) -> tuple[str, str] | None:
    normalized = re.sub(r"\s+", " ", text.strip().lower())
    if not normalized:
        return None

    if normalized in QUICK_POSITIVE or any(
        normalized.startswith(p) for p in ("ممنون", "عالی", "خوب بود")
    ):
        return ("positive", text.strip())

    if normalized in QUICK_NEGATIVE:
        return ("negative", "")

    for prefix in CORRECTION_PREFIXES:
        if normalized.startswith(prefix):
            return ("correction", text.strip())

    if len(normalized) > 12 and any(w in normalized for w in ("اشتباه", "غلط", "بد بود", "نفهمید")):
        return ("negative", text.strip())

    return None


def build_learning_context(chat_id: int) -> str:
    return db.build_learning_context(chat_id)


def feedback_summary(chat_id: int) -> str:
    return db.feedback_summary(chat_id)
