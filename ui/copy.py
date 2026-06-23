"""Centralized UI copy — glass-style hierarchy, consistent tone."""

GLASS_LINE = "┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈"


def section_title(icon: str, title: str) -> str:
    return f"{icon} {title}"


def breadcrumb(*parts: str) -> str:
    return " ▸ ".join(parts)


def welcome_message(chat_id: int, *, returning: bool = False) -> str:
    from user_settings import profile_summary, settings_summary

    headline = "خوش برگشتی" if returning else "خوش آمدی"
    intro = (
        "◈ Voice Agent\n"
        f"┊ {headline} به دستیار صوتی هوشمند\n"
        f"{GLASS_LINE}\n"
        "◇ چطور کار می‌کند؟\n"
        "▸ ویس یا متن بفرست — پاسخ صوتی می‌گیری\n"
        "▸ یادآور بساز — در زمان مقرر ویس می‌آید\n"
        "▸ لحن و صدا را از تنظیمات عوض کن\n"
        f"{GLASS_LINE}\n"
        f"⚡ {settings_summary(chat_id)}\n"
        f"{profile_summary(chat_id)}\n"
        f"{GLASS_LINE}\n"
        "از منوی شیشه‌ای پایین شروع کن."
    )
    return intro


def restart_message(chat_id: int) -> str:
    from user_settings import settings_summary

    return (
        "↻ شروع مجدد\n"
        f"{GLASS_LINE}\n"
        "┊ گفتگو از نو آغاز شد.\n"
        "┊ تنظیمات صدا و لحن حفظ می‌شود.\n"
        f"{GLASS_LINE}\n"
        f"⚡ {settings_summary(chat_id)}\n"
        f"{GLASS_LINE}\n"
        "ویس بفرست یا از منو انتخاب کن."
    )


def help_message() -> str:
    return (
        breadcrumb("🏠 خانه", "◎ راهنما")
        + "\n"
        + f"{GLASS_LINE}\n"
        "◇ گفتگو\n"
        "▸ ویس بفرست — تشخیص خودکار زبان و لهجه\n"
        "▸ متن بنویس — همان پاسخ صوتی\n"
        f"{GLASS_LINE}\n"
        "◇ یادآور\n"
        "▸ «۱۰ دقیقه دیگه بگو زنگ بزنم»\n"
        "▸ «فردا ساعت ۹ صبح بگه جلسه دارم»\n"
        "▸ «⏰ یادآور» برای لیست فعال‌ها\n"
        f"{GLASS_LINE}\n"
        "◇ کیفیت پاسخ\n"
        "▸ بعد از هر پاسخ 👍 یا 👎 بزن\n"
        "▸ «✏️ اصلاح» برای آموزش دقیق‌تر\n"
        f"{GLASS_LINE}\n"
        "◂ با «بازگشت» به خانه برمی‌گردی."
    )


def voice_hint_message() -> str:
    return (
        breadcrumb("🏠 خانه", "🎙 ویس")
        + "\n"
        + f"{GLASS_LINE}\n"
        "┊ دکمه میکروفون را نگه دار و صحبت کن.\n"
        "┊ پاسخ به‌صورت ویس با لحن انتخابی توست.\n"
        f"{GLASS_LINE}\n"
        "برای اخبار و جستجو، سوالت را واضح بپرس."
    )


def text_hint_message() -> str:
    return (
        breadcrumb("🏠 خانه", "✏️ متن")
        + "\n"
        + f"{GLASS_LINE}\n"
        "┊ پیام متنی بنویس.\n"
        "┊ پاسخ همچنان به‌صورت ویس ارسال می‌شود.\n"
        f"{GLASS_LINE}\n"
        "مناسب وقتی نمی‌خواهی ضبط کنی."
    )


def profile_message(chat_id: int) -> str:
    from feedback_store import feedback_summary
    from user_settings import profile_summary

    return (
        breadcrumb("🏠 خانه", "👤 پروفایل")
        + "\n"
        + f"{GLASS_LINE}\n"
        f"{profile_summary(chat_id)}\n"
        f"📚 {feedback_summary(chat_id)}\n"
        f"{GLASS_LINE}\n"
        "بازخوردت به پاسخ‌های بعدی کمک می‌کند."
    )


def learning_message(chat_id: int) -> str:
    from feedback_store import feedback_summary

    return (
        breadcrumb("🏠 خانه", "📚 یادگیری")
        + "\n"
        + f"{GLASS_LINE}\n"
        f"{feedback_summary(chat_id)}\n"
        f"{GLASS_LINE}\n"
        "▸ بعد از پاسخ: 👍 عالی / 👎 ضعیف\n"
        "▸ یا بنویس: «خوب بود» / «بد بود»\n"
        "▸ برای اصلاح دقیق: دکمه «✏️ اصلاح پاسخ»"
    )


def reminders_guide_message() -> str:
    return (
        breadcrumb("🏠 خانه", "⏰ یادآور")
        + "\n"
        + f"{GLASS_LINE}\n"
        "◇ نمونه ویس یا متن\n"
        "▸ ۵ دقیقه دیگه بگو دارو بخور\n"
        "▸ فردا ساعت ۸ صبح بگه ورزش\n"
        "▸ ۲ ساعت دیگه یادم بنداز تماس\n"
        f"{GLASS_LINE}\n"
        "◇ مدیریت\n"
        "▸ «⏰ یادآور» — لیست فعال\n"
        "▸ «لغو یادآوری ۲» — حذف یکی\n"
        "▸ «لغو همه یادآوری» — پاک کردن همه"
    )


def settings_message(chat_id: int) -> str:
    from user_settings import GENDER_LABELS, TONE_LABELS, get_settings

    settings = get_settings(chat_id)
    tone = TONE_LABELS.get(settings["tone"], settings["tone"])
    gender = GENDER_LABELS.get(settings["gender"], settings["gender"])
    return (
        breadcrumb("🏠 خانه", "⚙️ تنظیمات")
        + "\n"
        + f"{GLASS_LINE}\n"
        f"🗣 لحن فعال: {tone}\n"
        f"🔊 صدای فعال: {gender}\n"
        f"{GLASS_LINE}\n"
        "گزینه را بزن — همین پیام به‌روز می‌شود."
    )


def settings_saved_message(chat_id: int) -> str:
    from user_settings import settings_summary

    return (
        "✅ ذخیره شد\n"
        f"{GLASS_LINE}\n"
        f"⚡ {settings_summary(chat_id)}"
    )


def feedback_prompt() -> str:
    return f"{GLASS_LINE}\n⭐ این پاسخ چطور بود؟"


def reminder_created_message(reminder_id: int, when: str, message: str) -> str:
    return (
        "✅ یادآور ثبت شد\n"
        f"{GLASS_LINE}\n"
        f"🆔 #{reminder_id}\n"
        f"🕐 {when} (تهران)\n"
        f"📝 {message}\n"
        f"{GLASS_LINE}\n"
        "در زمان مقرر ویس + پیام می‌آید."
    )


def reminder_list_header() -> str:
    return breadcrumb("🏠 خانه", "⏰ یادآورها")


def empty_reminders_message() -> str:
    return (
        reminder_list_header()
        + "\n"
        + f"{GLASS_LINE}\n"
        "┊ یادآور فعالی نداری.\n"
        f"{GLASS_LINE}\n"
        "◇ مثال\n"
        "▸ ۱۰ دقیقه دیگه بگو زنگ بزنم\n"
        "▸ فردا ساعت ۹ صبح بگه جلسه دارم"
    )


def reminder_list_message(lines_body: str) -> str:
    return (
        reminder_list_header()
        + "\n"
        + f"{GLASS_LINE}\n"
        + lines_body
        + f"\n{GLASS_LINE}\n"
        "▸ لغو: «لغو یادآوری ۲»"
    )
