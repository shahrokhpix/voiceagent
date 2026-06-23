import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import db

logger = logging.getLogger("voiceagent")

TEHRAN = ZoneInfo("Asia/Tehran")
PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")

PERSIAN_NUMBER_WORDS = {
    "صفر": 0,
    "یک": 1,
    "یه": 1,
    "دو": 2,
    "سه": 3,
    "چهار": 4,
    "پنج": 5,
    "شش": 6,
    "هفت": 7,
    "هشت": 8,
    "نه": 9,
    "ده": 10,
    "یازده": 11,
    "دوازده": 12,
    "سیزده": 13,
    "چهارده": 14,
    "پانزده": 15,
    "شانزده": 16,
    "هفده": 17,
    "هجده": 18,
    "نوزده": 19,
    "بیست": 20,
    "سی": 30,
    "چهل": 40,
    "پنجاه": 50,
}

REMINDER_KEYWORDS = (
    "یادآوری",
    "یادآور",
    "یادم بنداز",
    "یادم بیار",
    "یاد بنداز",
    "یادم بندازه",
    "آلارم",
    "یادم بندازید",
    "remind me",
    "reminder",
)

LIST_COMMANDS = (
    "/reminders",
    "/یادآوری",
    "/یادآوری‌ها",
    "یادآوری‌هام",
    "یادآوری هام",
    "لیست یادآوری",
    "یادآوری‌های من",
    "⏰ یادآوری‌ها",
    "⏰ یادآور",
)

CANCEL_ALL_COMMANDS = ("لغو همه یادآوری", "حذف همه یادآوری", "لغو یادآوری‌ها")

RELATIVE_MINUTES = re.compile(
    r"(\d+)\s*(?:دقیقه|دقیقه‌ای|min(?:ute)?s?)(?:\s*(?:دیگه|دیگر|بعد|later))?",
    re.IGNORECASE,
)
RELATIVE_HOURS = re.compile(
    r"(\d+)\s*(?:ساعت|hour?s?)(?:\s*(?:دیگه|دیگر|بعد|later))?",
    re.IGNORECASE,
)
AT_TIME = re.compile(
    r"(?:ساعت\s*)?(\d{1,2})(?:[:：\.](\d{1,2}))?\s*(صبح|ظهر|بعدازظهر|عصر|شب)?",
    re.IGNORECASE,
)
CLOCK_AND_MINUTE = re.compile(
    r"(?:ساعت\s*)?(\d{1,2})\s*و\s*(\d{1,2})(?:\s*دقیقه)?(?!\s*(?:دیگه|دیگر|بعد))",
    re.IGNORECASE,
)
MESSAGE_SPLIT = re.compile(r"\s+(?:بگه|بگو|که|:)\s+", re.IGNORECASE)
CANCEL_ONE = re.compile(r"(?:لغو|حذف|کنسل)\s*(?:یادآوری)?\s*#?(\d+)", re.IGNORECASE)


@dataclass(frozen=True)
class ParsedReminder:
    message: str
    remind_at: datetime


def expand_persian_number_words(text: str) -> str:
    for word, value in sorted(
        PERSIAN_NUMBER_WORDS.items(),
        key=lambda item: len(item[0]),
        reverse=True,
    ):
        text = re.sub(
            rf"\b{re.escape(word)}\b",
            str(value),
            text,
            flags=re.IGNORECASE,
        )
    return text


def normalize_text(text: str) -> str:
    text = text.translate(PERSIAN_DIGITS).strip()
    text = re.sub(r"بعد\s*از\s*ظهر", "بعدازظهر", text, flags=re.IGNORECASE)
    text = re.sub(r"قبل\s*از\s*ظهر", "صبح", text, flags=re.IGNORECASE)
    return expand_persian_number_words(text)


def has_time_hint(text: str) -> bool:
    return bool(
        RELATIVE_MINUTES.search(text)
        or RELATIVE_HOURS.search(text)
        or AT_TIME.search(text)
        or re.search(r"\b(فردا|امروز|tomorrow|today)\b", text, re.IGNORECASE)
    )


def is_reminder_intent(text: str) -> bool:
    lowered = normalize_text(text).lower()
    if any(keyword in lowered for keyword in REMINDER_KEYWORDS):
        return True
    if re.search(r"\b(?:بگو|بگه|بگید)\b", lowered) and has_time_hint(lowered):
        return True
    return False


def is_list_reminders_command(text: str) -> bool:
    return normalize_text(text).strip() in LIST_COMMANDS


def is_cancel_all_command(text: str) -> bool:
    return normalize_text(text).strip() in CANCEL_ALL_COMMANDS


def parse_cancel_id(text: str) -> int | None:
    match = CANCEL_ONE.search(normalize_text(text))
    if not match:
        return None
    return int(match.group(1))


def now_tehran() -> datetime:
    return datetime.now(TEHRAN)


def to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TEHRAN)
    return dt.astimezone(timezone.utc)


def format_tehran(dt: datetime) -> str:
    local = dt.astimezone(TEHRAN) if dt.tzinfo else dt.replace(tzinfo=TEHRAN)
    return local.strftime("%Y/%m/%d ساعت %H:%M")


def format_tehran_from_iso(iso_value: str) -> str:
    return format_tehran(datetime.fromisoformat(iso_value))


def _adjust_hour(hour: int, period: str | None) -> int:
    period = (period or "").lower()
    if period in ("عصر", "بعدازظهر", "شب"):
        if hour < 12:
            hour += 12
    elif period == "ظهر" and hour < 12:
        hour = 12
    elif period == "صبح" and hour == 12:
        hour = 0
    return hour % 24


def _next_datetime(hour: int, minute: int, day_offset: int = 0) -> datetime:
    base = now_tehran() + timedelta(days=day_offset)
    candidate = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if day_offset == 0 and candidate <= now_tehran():
        candidate += timedelta(days=1)
    return candidate


def _extract_message(text: str, time_spans: list[tuple[int, int]]) -> str:
    split_match = MESSAGE_SPLIT.search(text)
    if split_match:
        message = text[split_match.end() :].strip()
    else:
        message = text
        for start, end in sorted(time_spans, reverse=True):
            message = message[:start] + " " + message[end:]
        for keyword in sorted(REMINDER_KEYWORDS, key=len, reverse=True):
            message = re.sub(
                rf"\s*{re.escape(keyword)}\s*",
                " ",
                message,
                flags=re.IGNORECASE,
            )

    message = re.sub(
        r"\b(امروز|فردا|پس‌فردا|پس فردا|دیگه|دیگر|بعد|later|at)\b",
        " ",
        message,
        flags=re.IGNORECASE,
    )
    message = re.sub(r"\s+", " ", message).strip(" ،.-")
    return message


def parse_reminder(text: str) -> ParsedReminder | None:
    raw = normalize_text(text)
    if not raw:
        return None
    if not is_reminder_intent(raw) and not has_time_hint(raw):
        return None

    lowered = raw.lower()
    time_spans: list[tuple[int, int]] = []
    remind_at: datetime | None = None

    clock_match = CLOCK_AND_MINUTE.search(raw)
    if clock_match:
        hour = _adjust_hour(int(clock_match.group(1)), None)
        minute = int(clock_match.group(2))
        if hour <= 23 and minute <= 59:
            day_offset = 0
            if "فردا" in lowered or "tomorrow" in lowered:
                day_offset = 1
            elif "پس‌فردا" in lowered or "پس فردا" in lowered:
                day_offset = 2
            remind_at = _next_datetime(hour, minute, day_offset=day_offset)
            time_spans.append(clock_match.span())

    minute_match = None if remind_at else RELATIVE_MINUTES.search(raw)
    if minute_match:
        minutes = int(minute_match.group(1))
        if minutes < 1 or minutes > 60 * 24 * 30:
            return None
        remind_at = now_tehran() + timedelta(minutes=minutes)
        time_spans.append(minute_match.span())

    if remind_at is None:
        hour_match = RELATIVE_HOURS.search(raw)
        if hour_match:
            hours = int(hour_match.group(1))
            if hours < 1 or hours > 24 * 30:
                return None
            remind_at = now_tehran() + timedelta(hours=hours)
            time_spans.append(hour_match.span())

    if remind_at is None:
        time_match = AT_TIME.search(raw)
        if time_match:
            hour = _adjust_hour(int(time_match.group(1)), time_match.group(3))
            minute = int(time_match.group(2) or 0)
            if hour > 23 or minute > 59:
                return None
            day_offset = 0
            if "فردا" in lowered or "tomorrow" in lowered:
                day_offset = 1
            elif "پس‌فردا" in lowered or "پس فردا" in lowered:
                day_offset = 2
            remind_at = _next_datetime(hour, minute, day_offset=day_offset)
            time_spans.append(time_match.span())

    if remind_at is None:
        return None

    message = _extract_message(raw, time_spans)
    if len(message) < 2:
        return None

    if remind_at <= now_tehran():
        return None

    return ParsedReminder(message=message, remind_at=to_utc(remind_at))


def format_reminders_list(chat_id: int) -> str:
    from ui.copy import empty_reminders_message, reminder_list_message

    items = db.get_pending_reminders(chat_id)
    if not items:
        return empty_reminders_message()

    lines = []
    for item in items:
        when = format_tehran_from_iso(item["remind_at"])
        lines.append(f"#{item['id']} — {when}")
        lines.append(f"   📝 {item['message']}")
    return reminder_list_message("\n".join(lines))


def parse_reminder_from_ai(
    reminder_message: str,
    remind_at_tehran: str,
) -> ParsedReminder | None:
    """Build ParsedReminder from LLM intent output."""
    if not reminder_message or not remind_at_tehran:
        return None
    try:
        dt = datetime.fromisoformat(remind_at_tehran.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TEHRAN)
        remind_utc = to_utc(dt)
        if remind_utc <= datetime.now(timezone.utc):
            return None
        return ParsedReminder(message=reminder_message.strip(), remind_at=remind_utc)
    except (ValueError, TypeError):
        return None


def try_handle_reminder(bale, chat_id: int, text: str, ai=None) -> bool:
    from ui.copy import reminder_created_message, reminders_guide_message
    from ui.keyboards import back_inline_keyboard, main_inline_keyboard

    normalized = normalize_text(text).strip()

    if is_list_reminders_command(normalized):
        body = reminders_guide_message() + "\n\n" + format_reminders_list(chat_id)
        bale.send_message(
            chat_id,
            body,
            reply_markup=back_inline_keyboard(),
        )
        return True

    if is_cancel_all_command(normalized):
        count = db.cancel_all_reminders(chat_id)
        bale.send_message(
            chat_id,
            f"✅ {count} یادآوری لغو شد.",
            reply_markup=main_inline_keyboard(),
        )
        db.log_interaction(chat_id, "reminder_cancel_all", str(count))
        return True

    cancel_id = parse_cancel_id(normalized)
    if cancel_id is not None:
        if db.cancel_reminder(chat_id, cancel_id):
            bale.send_message(
                chat_id,
                f"✅ یادآوری #{cancel_id} لغو شد.",
                reply_markup=main_inline_keyboard(),
            )
            db.log_interaction(chat_id, "reminder_cancel", str(cancel_id))
        else:
            bale.send_message(
                chat_id,
                f"⚠️ یادآوری #{cancel_id} پیدا نشد یا قبلاً ارسال شده.",
                reply_markup=main_inline_keyboard(),
            )
        return True

    # LLM intent analysis (primary for voice messages)
    if ai is not None:
        from intent_router import analyze_intent

        routed = analyze_intent(ai, text, now_tehran=format_tehran(now_tehran()))
        if routed and routed.confidence >= 0.65:
            if routed.intent == "reminder_list":
                body = reminders_guide_message() + "\n\n" + format_reminders_list(chat_id)
                bale.send_message(chat_id, body, reply_markup=back_inline_keyboard())
                return True
            if routed.intent == "reminder_cancel" and routed.cancel_id:
                if db.cancel_reminder(chat_id, routed.cancel_id):
                    bale.send_message(
                        chat_id,
                        f"✅ یادآوری #{routed.cancel_id} لغو شد.",
                        reply_markup=main_inline_keyboard(),
                    )
                else:
                    bale.send_message(
                        chat_id,
                        f"⚠️ یادآوری #{routed.cancel_id} پیدا نشد.",
                        reply_markup=main_inline_keyboard(),
                    )
                return True
            if routed.intent == "reminder_create":
                parsed_ai = parse_reminder_from_ai(
                    routed.reminder_message or text,
                    routed.reminder_at_tehran,
                )
                if parsed_ai:
                    try:
                        reminder_id = db.create_reminder(
                            chat_id,
                            parsed_ai.message,
                            parsed_ai.remind_at,
                            source_text=text,
                        )
                    except ValueError as exc:
                        bale.send_message(
                            chat_id, f"⚠️ {exc}", reply_markup=main_inline_keyboard()
                        )
                        return True
                    when = format_tehran(parsed_ai.remind_at)
                    bale.send_message(
                        chat_id,
                        reminder_created_message(reminder_id, when, parsed_ai.message),
                        reply_markup=main_inline_keyboard(),
                    )
                    db.log_interaction(chat_id, "reminder_create", f"#{reminder_id} @ {when}")
                    logger.info(
                        "Reminder #%s (AI) for chat %s at %s",
                        reminder_id,
                        chat_id,
                        when,
                    )
                    return True

    parsed = parse_reminder(text)
    if not parsed:
        if is_reminder_intent(text):
            bale.send_message(
                chat_id,
                "⚠️ زمان یادآوری را متوجه نشدم.\n\n"
                "مثال:\n"
                "• ۱۰ دقیقه دیگه یادم بنداز زنگ بزنم خونه\n"
                "• فردا ساعت ۹ صبح بگه جلسه داری با علی",
                reply_markup=main_inline_keyboard(),
            )
            return True
        return False

    try:
        reminder_id = db.create_reminder(
            chat_id,
            parsed.message,
            parsed.remind_at,
            source_text=text,
        )
    except ValueError as exc:
        bale.send_message(chat_id, f"⚠️ {exc}", reply_markup=main_inline_keyboard())
        return True

    when = format_tehran(parsed.remind_at)
    bale.send_message(
        chat_id,
        reminder_created_message(reminder_id, when, parsed.message),
        reply_markup=main_inline_keyboard(),
    )
    db.log_interaction(chat_id, "reminder_create", f"#{reminder_id} @ {when}")
    logger.info("Reminder #%s set for chat %s at %s", reminder_id, chat_id, when)
    return True
