import db

DEFAULT_SETTINGS = {
    "tone": "casual",
    "gender": "female",
    "settings_menu_message_id": None,
}

TONE_LABELS = {
    "casual": "خودمونی",
    "formal": "رسمی",
    "funny": "شوخ",
    "calm": "آرام",
}

GENDER_LABELS = {
    "male": "مرد",
    "female": "زن",
}

GENDER_VOICES = {
    "male": "echo",
    "female": "nova",
}

MAX_HISTORY_MESSAGES = db.MAX_HISTORY_MESSAGES


def get_settings(chat_id: int) -> dict:
    row = db.get_user_row(chat_id)
    return {
        "tone": row["tone"],
        "gender": row["gender"],
        "settings_menu_message_id": row["settings_menu_message_id"],
        "awaiting_correction": bool(row["awaiting_correction"]),
        "message_count": row["message_count"],
    }


def update_settings(chat_id: int, **changes) -> dict:
    db.update_user(chat_id, **changes)
    return get_settings(chat_id)


def get_history(chat_id: int) -> list[dict]:
    return db.get_history(chat_id, MAX_HISTORY_MESSAGES)


def append_history(chat_id: int, user_text: str, assistant_text: str) -> None:
    db.append_history(chat_id, user_text, assistant_text)


def get_settings_menu_message_id(chat_id: int) -> int | None:
    value = get_settings(chat_id).get("settings_menu_message_id")
    return int(value) if value else None


def set_settings_menu_message_id(chat_id: int, message_id: int | None) -> None:
    db.update_user(chat_id, settings_menu_message_id=message_id)


def clear_settings_menu_message_id(chat_id: int) -> None:
    set_settings_menu_message_id(chat_id, None)


def settings_summary(chat_id: int) -> str:
    settings = get_settings(chat_id)
    tone = TONE_LABELS.get(settings["tone"], settings["tone"])
    gender = GENDER_LABELS.get(settings["gender"], settings["gender"])
    return f"لحن: {tone} | صدا: {gender}"


def profile_summary(chat_id: int) -> str:
    profile = db.get_user_profile(chat_id)
    tone = TONE_LABELS.get(profile["tone"], profile["tone"])
    gender = GENDER_LABELS.get(profile["gender"], profile["gender"])
    return (
        f"🗣 لحن: {tone}\n"
        f"🔊 صدا: {gender}\n"
        f"💬 گفتگوها: {profile['message_count']}\n"
        f"📝 پیام‌ها: {profile['total_messages']}"
    )
