"""Inline keyboards — glass-style navigation."""

BUTTONS = {
    "voice": "🎙 ویس بفرست",
    "text": "✏️ بنویس",
    "reminders": "⏰ یادآور",
    "settings": "⚙️ تنظیمات",
    "help": "◎ راهنما",
    "profile": "👤 پروفایل",
    "learning": "📚 یادگیری",
    "restart": "↻ شروع مجدد",
    "home": "🏠 خانه",
    "back": "◂ بازگشت",
}

LEGACY_BUTTONS = {
    "voice_hint": "🎙 ارسال ویس",
    "text_hint": "💬 ارسال متن",
    "reminders_old": "⏰ یادآوری‌ها",
    "settings_old": "⚙️ تنظیمات",
    "learning_old": "📚 یادگیری من",
    "profile_old": "👤 پروفایل من",
    "home_old": "🏠 منوی اصلی",
}

_MENU_ACTIONS = set(BUTTONS.values()) | set(LEGACY_BUTTONS.values()) | {
    "/start",
    "شروع",
    "/settings",
    "/تنظیمات",
    "تنظیمات",
    "⚙️",
    "/profile",
    "/پروفایل",
    "پروفایل من",
    "/feedback",
    "/یادگیری",
    "یادگیری من",
    "/reminders",
    "/یادآوری",
    "/یادآوری‌ها",
    "یادآوری‌هام",
    "یادآوری هام",
    "لیست یادآوری",
    "یادآوری‌های من",
}


def is_menu_action(text: str) -> bool:
    return text.strip() in _MENU_ACTIONS


def remove_reply_keyboard() -> dict:
    return {"remove_keyboard": True}


def main_inline_keyboard() -> dict:
    b = BUTTONS
    return {
        "inline_keyboard": [
            [
                {"text": b["voice"], "callback_data": "nav:voice"},
                {"text": b["text"], "callback_data": "nav:text"},
            ],
            [
                {"text": b["reminders"], "callback_data": "nav:reminders"},
                {"text": b["settings"], "callback_data": "nav:settings"},
            ],
            [
                {"text": b["help"], "callback_data": "nav:help"},
                {"text": b["profile"], "callback_data": "nav:profile"},
            ],
            [
                {"text": b["learning"], "callback_data": "nav:learning"},
                {"text": b["restart"], "callback_data": "nav:restart"},
            ],
        ]
    }


def back_inline_keyboard() -> dict:
    return {
        "inline_keyboard": [
            [{"text": BUTTONS["back"], "callback_data": "nav:home"}],
        ]
    }


# Backward-compatible aliases
main_reply_keyboard = main_inline_keyboard
section_reply_keyboard = back_inline_keyboard


def _selected(current: str, value: str) -> str:
    return "◉" if current == value else "○"


def settings_keyboard(chat_id: int) -> dict:
    from user_settings import get_settings

    settings = get_settings(chat_id)
    current_tone = settings["tone"]
    current_gender = settings["gender"]

    tone_options = (
        ("casual", "😊", "خودمونی"),
        ("formal", "🎩", "رسمی"),
        ("funny", "😄", "شوخ"),
        ("calm", "🌙", "آرام"),
    )
    gender_options = (
        ("male", "👨", "مرد"),
        ("female", "👩", "زن"),
    )

    tone_row_1 = []
    tone_row_2 = []
    for index, (key, emoji, label) in enumerate(tone_options):
        button = {
            "text": f"{_selected(current_tone, key)} {emoji} {label}",
            "callback_data": f"tone:{key}",
        }
        if index < 2:
            tone_row_1.append(button)
        else:
            tone_row_2.append(button)

    gender_row = [
        {
            "text": f"{_selected(current_gender, key)} {emoji} {label}",
            "callback_data": f"gender:{key}",
        }
        for key, emoji, label in gender_options
    ]

    return {
        "inline_keyboard": [
            [{"text": "┊ 🎛 لحن گفتار", "callback_data": "noop"}],
            tone_row_1,
            tone_row_2,
            [{"text": "┊ 🔊 نوع صدا", "callback_data": "noop"}],
            gender_row,
            [
                {"text": "✓ ذخیره", "callback_data": "menu:close"},
                {"text": "◂ بازگشت", "callback_data": "nav:home"},
            ],
        ]
    }


def feedback_keyboard() -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": "👍 عالی", "callback_data": "fb:up"},
                {"text": "👎 ضعیف", "callback_data": "fb:down"},
            ],
            [{"text": "✏️ اصلاح پاسخ", "callback_data": "fb:fix"}],
            [{"text": "◂ بازگشت به خانه", "callback_data": "nav:home"}],
        ]
    }


def settings_reopen_keyboard() -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": "⚙️ تنظیمات", "callback_data": "nav:settings"},
                {"text": "🏠 خانه", "callback_data": "nav:home"},
            ]
        ]
    }
