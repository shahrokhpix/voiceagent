#!/usr/bin/env python3
import atexit
import logging
import os
import sys
import tempfile
from pathlib import Path

from dotenv import load_dotenv

import db
from assistant import (
    build_tts_instructions,
    get_tts_speed,
    get_tts_voice,
    optimize_for_tts,
)
from attachments import (
    attachments_from_search,
    deliver_attachments,
    merge_attachments,
    should_include_search_attachments,
)
from feedback_store import (
    detect_text_feedback,
    is_awaiting_correction,
    record_correction,
    record_negative,
    record_positive,
    save_last_turn,
    set_awaiting_correction,
)
from feedback_ui import FEEDBACK_PROMPT, feedback_keyboard
from language_detect import detect_speech_profile
from main_keyboard import (
    MAIN_MENU_BUTTONS,
    is_main_menu_action,
    main_inline_keyboard,
    remove_reply_keyboard,
)
from reminder_scheduler import start_reminder_scheduler
from reminders import format_reminders_list, try_handle_reminder
from structured_reply import build_structured_messages, parse_structured_reply
from ui.copy import (
    GLASS_LINE,
    help_message,
    learning_message,
    profile_message,
    reminders_guide_message,
    restart_message,
    voice_hint_message,
    welcome_message,
)
from ui.keyboards import BUTTONS, back_inline_keyboard
from web_search import needs_search, search_web_results
from bale_client import BaleClient
from gapgpt_client import GapGPTClient, RateLimitError, TTSFailedError
from settings_ui import (
    settings_keyboard,
    settings_message,
    settings_reopen_keyboard,
    settings_saved_message,
)
from user_settings import (
    GENDER_LABELS,
    TONE_LABELS,
    append_history,
    get_history,
    get_settings,
    get_settings_menu_message_id,
    set_settings_menu_message_id,
    update_settings,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("voiceagent")
PID_FILE = Path(__file__).resolve().parent / "bot.pid"

NAV_LABELS = {
    "home": "خانه",
    "voice": "ویس",
    "text": "متن",
    "help": "راهنما",
    "profile": "پروفایل",
    "learning": "یادگیری",
    "reminders": "یادآور",
    "settings": "تنظیمات",
}


def acquire_single_instance_lock() -> None:
    if PID_FILE.exists():
        old_pid = PID_FILE.read_text().strip()
        if old_pid.isdigit():
            try:
                os.kill(int(old_pid), 0)
                logger.error("ربات قبلاً در حال اجراست (PID %s).", old_pid)
                sys.exit(1)
            except OSError:
                pass

    PID_FILE.write_text(str(os.getpid()))

    def cleanup() -> None:
        PID_FILE.unlink(missing_ok=True)

    atexit.register(cleanup)


def get_clients() -> tuple[BaleClient, GapGPTClient]:
    load_dotenv()
    bale_token = os.environ.get("BALE_BOT_TOKEN")
    gapgpt_key = os.environ.get("GAPGPT_API_KEY")
    gapgpt_base = os.environ.get("GAPGPT_BASE_URL", "https://api.gapgpt.app/v1")

    if not bale_token or not gapgpt_key:
        raise RuntimeError("BALE_BOT_TOKEN و GAPGPT_API_KEY را در فایل .env تنظیم کنید.")

    return BaleClient(bale_token), GapGPTClient.from_env(gapgpt_key, gapgpt_base)


def extract_voice_file_id(message: dict) -> str | None:
    voice = message.get("voice")
    if voice:
        return voice["file_id"]
    audio = message.get("audio")
    if audio:
        return audio["file_id"]
    return None


def is_feedback_stats_command(text: str) -> bool:
    return text in (
        "/feedback",
        "/یادگیری",
        "یادگیری من",
        MAIN_MENU_BUTTONS["learning"],
        BUTTONS["learning"],
    )


def is_settings_command(text: str) -> bool:
    return text in (
        "/settings",
        "/تنظیمات",
        "تنظیمات",
        "⚙️",
        MAIN_MENU_BUTTONS["settings"],
        BUTTONS["settings"],
    )


def is_start_command(text: str) -> bool:
    return text in ("/start", "شروع", MAIN_MENU_BUTTONS["home"], BUTTONS["home"])


def is_restart_command(text: str) -> bool:
    return text in (BUTTONS["restart"], "/restart", "شروع مجدد")


def is_back_command(text: str) -> bool:
    return text in (BUTTONS["back"], "بازگشت", "◂ بازگشت")


def is_help_command(text: str) -> bool:
    return text in (BUTTONS["help"], "/help", "راهنما", "◎ راهنما")


def is_profile_command(text: str) -> bool:
    return text in (
        "/profile",
        "/پروفایل",
        "پروفایل من",
        MAIN_MENU_BUTTONS["profile"],
        BUTTONS["profile"],
    )


def handle_feedback_message(bale: BaleClient, chat_id: int, text: str) -> bool:
    if is_awaiting_correction(chat_id):
        if record_correction(chat_id, text):
            bale.send_message(
                chat_id,
                "✅ بازخورد شما ثبت شد. پاسخ‌های بعدی بر اساس آن بهبود می‌یابد.",
                reply_markup=main_inline_keyboard(),
            )
            logger.info("Stored correction for chat %s", chat_id)
            return True
        bale.send_message(
            chat_id,
            "⚠️ ابتدا یک سوال بپرسید، سپس اصلاح را ارسال کنید.",
            reply_markup=main_inline_keyboard(),
        )
        set_awaiting_correction(chat_id, False)
        return True

    detected = detect_text_feedback(text)
    if not detected:
        return False

    kind, payload = detected
    if kind == "positive":
        if record_positive(chat_id, payload):
            bale.send_message(
                chat_id,
                "✅ ممنون. این سبک پاسخ برای شما ذخیره شد.",
                reply_markup=main_inline_keyboard(),
            )
            logger.info("Positive feedback for chat %s", chat_id)
        else:
            bale.send_message(
                chat_id,
                "⚠️ ابتدا یک سوال بپرسید، سپس بازخورد دهید.",
                reply_markup=main_inline_keyboard(),
            )
        return True

    if kind == "negative":
        if record_negative(chat_id, payload):
            bale.send_message(
                chat_id,
                "✅ دریافت شد. پاسخ‌های بعدی اصلاح خواهد شد.\n"
                "در صورت تمایل دقیق‌تر بنویسید چگونه باید پاسخ می‌دادم.",
                reply_markup=main_inline_keyboard(),
            )
            logger.info("Negative feedback for chat %s", chat_id)
        else:
            bale.send_message(chat_id, "اول یه سوال بپرس، بعد بازخورد بده.")
        return True

    if kind == "correction":
        if record_correction(chat_id, payload):
            bale.send_message(
                chat_id,
                "✅ اصلاح شما در پایگاه داده ذخیره شد.",
                reply_markup=main_inline_keyboard(),
            )
            logger.info("Text correction for chat %s", chat_id)
        else:
            bale.send_message(chat_id, "اول یه سوال بپرس تا بتونم اصلاحت رو یاد بگیرم.")
        return True

    return False


def reply_with_voice(
    bale: BaleClient,
    ai: GapGPTClient,
    chat_id: int,
    user_text: str,
) -> None:
    settings = get_settings(chat_id)
    history = get_history(chat_id)
    speech_profile = detect_speech_profile(user_text)

    bale.send_chat_action(chat_id, "typing")
    search_results: list[dict] = []
    if needs_search(user_text) or should_include_search_attachments(user_text):
        bale.send_chat_action(chat_id, "typing")
        search_results = search_web_results(user_text, max_results=6)
        if search_results:
            logger.info("Searching web for chat %s (%d hits)", chat_id, len(search_results))

    logger.info(
        "Speech profile for %s: %s (lang=%s)",
        chat_id,
        speech_profile.label_fa,
        speech_profile.language,
    )

    messages = build_structured_messages(
        user_text,
        settings["tone"],
        history,
        speech_profile,
        chat_id,
        search_results=search_results or None,
    )
    parsed = parse_structured_reply(ai.chat_structured(messages))
    if not parsed.speech:
        from assistant import build_messages

        plain = ai.chat(
            build_messages(
                user_text,
                settings["tone"],
                history,
                speech_profile,
                chat_id,
            )
        )
        parsed = parse_structured_reply(plain, fallback_speech=plain)
    extra_attachments = (
        attachments_from_search(search_results)
        if search_results and should_include_search_attachments(user_text)
        else []
    )
    attachments = merge_attachments(parsed.attachments, extra_attachments)

    reply_text = optimize_for_tts(parsed.speech, speech_profile)
    if not reply_text:
        bale.send_message(chat_id, "جوابی نگرفتم. دوباره بفرست.")
        return

    logger.info("Reply for %s: %s", chat_id, reply_text[:120])
    save_last_turn(chat_id, user_text, reply_text)
    append_history(chat_id, user_text, reply_text)
    db.log_interaction(chat_id, "reply", user_text[:120])

    bale.send_chat_action(chat_id, "upload_voice")
    voice_path = ai.text_to_voice_ogg(
        reply_text,
        voice=get_tts_voice(settings["gender"]),
        instructions=build_tts_instructions(
            settings["tone"], settings["gender"], speech_profile
        ),
        speed=get_tts_speed(settings["tone"], ai.tts_speed),
        gender=settings["gender"],
        tone=settings["tone"],
        language=speech_profile.tts_language,
    )
    try:
        try:
            bale.send_voice(chat_id, voice_path)
            logger.info("Voice sent to chat %s", chat_id)
        except Exception:
            logger.exception("send_voice failed for chat %s, sending text fallback", chat_id)
            bale.send_message(chat_id, f"📝 {reply_text}")
        if attachments:
            deliver_attachments(bale, chat_id, attachments)
            db.log_interaction(chat_id, "attachments", str(len(attachments)))
        bale.send_message(chat_id, FEEDBACK_PROMPT, reply_markup=feedback_keyboard())
    finally:
        voice_path.unlink(missing_ok=True)


def process_voice_message(
    bale: BaleClient,
    ai: GapGPTClient,
    chat_id: int,
    file_id: str,
) -> None:
    bale.send_chat_action(chat_id, "record_voice")

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        input_audio = tmp_path / "input.ogg"
        bale.download_file(file_id, input_audio)

        logger.info("Transcribing voice for chat %s", chat_id)
        user_text = ai.transcribe(input_audio)
        logger.info("Transcribed: %s", user_text)

        if not user_text:
            bale.send_message(chat_id, "صدا رو نفهمیدم. دوباره ویس بفرست.")
            return

        if handle_feedback_message(bale, chat_id, user_text):
            return

        if try_handle_reminder(bale, chat_id, user_text, ai=ai):
            return

        reply_with_voice(bale, ai, chat_id, user_text)


def process_text_message(
    bale: BaleClient,
    ai: GapGPTClient,
    chat_id: int,
    text: str,
) -> None:
    reply_with_voice(bale, ai, chat_id, text)


def reminders_screen_text(chat_id: int) -> str:
    return reminders_guide_message() + "\n\n" + format_reminders_list(chat_id)


def screen_for_nav(chat_id: int, nav: str, *, returning: bool = False) -> tuple[str, dict]:
    if nav == "home":
        return welcome_message(chat_id, returning=returning), main_inline_keyboard()
    if nav == "voice":
        return voice_hint_message(), back_inline_keyboard()
    if nav == "text":
        from ui.copy import text_hint_message

        return text_hint_message(), back_inline_keyboard()
    if nav == "help":
        return help_message(), back_inline_keyboard()
    if nav == "profile":
        return profile_message(chat_id), back_inline_keyboard()
    if nav == "learning":
        return learning_message(chat_id), back_inline_keyboard()
    if nav == "reminders":
        return reminders_screen_text(chat_id), back_inline_keyboard()
    if nav == "settings":
        return settings_message(chat_id), settings_keyboard(chat_id)
    if nav == "restart":
        return restart_message(chat_id), main_inline_keyboard()
    return welcome_message(chat_id, returning=returning), main_inline_keyboard()


def present_screen(
    bale: BaleClient,
    chat_id: int,
    text: str,
    markup: dict,
    message_id: int | None = None,
) -> int:
    if message_id:
        try:
            bale.edit_message_text(chat_id, message_id, text, reply_markup=markup)
            return message_id
        except Exception:
            logger.warning("Could not edit screen for chat %s", chat_id)

    result = bale.send_message(chat_id, text, reply_markup=markup)
    return result["message_id"]


def clear_reply_keyboard(bale: BaleClient, chat_id: int) -> None:
    try:
        bale.send_message(chat_id, "\u200b", reply_markup=remove_reply_keyboard())
    except Exception:
        logger.debug("Could not remove legacy reply keyboard for chat %s", chat_id)


def send_home_menu(bale: BaleClient, chat_id: int, *, returning: bool = False) -> None:
    clear_reply_keyboard(bale, chat_id)
    profile = db.get_user_profile(chat_id)
    text, markup = screen_for_nav(
        chat_id,
        "home",
        returning=returning or profile["message_count"] > 0,
    )
    message_id = present_screen(bale, chat_id, text, markup)
    set_settings_menu_message_id(chat_id, message_id)


def restart_session(
    bale: BaleClient,
    chat_id: int,
    message_id: int | None = None,
) -> None:
    set_awaiting_correction(chat_id, False)
    text, markup = screen_for_nav(chat_id, "restart")
    present_screen(bale, chat_id, text, markup, message_id=message_id)
    db.log_interaction(chat_id, "restart")


def open_settings_menu(
    bale: BaleClient,
    chat_id: int,
    message_id: int | None = None,
) -> None:
    text, markup = screen_for_nav(chat_id, "settings")
    stored_id = message_id or get_settings_menu_message_id(chat_id)
    new_id = present_screen(bale, chat_id, text, markup, message_id=stored_id)
    set_settings_menu_message_id(chat_id, new_id)


def update_settings_menu(bale: BaleClient, chat_id: int, message_id: int) -> None:
    bale.edit_message_text(
        chat_id,
        message_id,
        settings_message(chat_id),
        reply_markup=settings_keyboard(chat_id),
    )


def close_settings_menu(bale: BaleClient, chat_id: int, message_id: int) -> None:
    bale.edit_message_text(
        chat_id,
        message_id,
        settings_saved_message(chat_id),
        reply_markup=settings_reopen_keyboard(),
    )


def handle_nav(
    bale: BaleClient,
    chat_id: int,
    nav: str,
    message_id: int | None,
    callback_id: str,
) -> None:
    if nav == "restart":
        restart_session(bale, chat_id, message_id=message_id)
        bale.answer_callback_query(callback_id, text="از نو شروع شد")
        return

    profile = db.get_user_profile(chat_id)
    returning = profile["message_count"] > 0
    text, markup = screen_for_nav(
        chat_id,
        nav,
        returning=(nav == "home" and returning),
    )

    if nav == "settings":
        db.log_interaction(chat_id, "open_settings")

    new_id = present_screen(bale, chat_id, text, markup, message_id=message_id)
    if nav in ("home", "settings"):
        set_settings_menu_message_id(chat_id, new_id)

    label = NAV_LABELS.get(nav, "")
    bale.answer_callback_query(callback_id, text=label or None)


def handle_main_menu_action(bale: BaleClient, chat_id: int, text: str) -> bool:
    if not is_main_menu_action(text):
        return False

    nav_map = {
        BUTTONS["voice"]: "voice",
        BUTTONS["text"]: "text",
        BUTTONS["help"]: "help",
        BUTTONS["profile"]: "profile",
        BUTTONS["learning"]: "learning",
        BUTTONS["reminders"]: "reminders",
        BUTTONS["settings"]: "settings",
        BUTTONS["restart"]: "restart",
        BUTTONS["home"]: "home",
        BUTTONS["back"]: "home",
        "🎙 ارسال ویس": "voice",
        "💬 ارسال متن": "text",
        "⏰ یادآوری‌ها": "reminders",
        "📚 یادگیری من": "learning",
        "👤 پروفایل من": "profile",
        "🏠 منوی اصلی": "home",
    }
    nav = nav_map.get(text)
    if not nav:
        return False

    if nav == "restart":
        restart_session(bale, chat_id)
        return True

    if nav == "home":
        profile = db.get_user_profile(chat_id)
        send_home_menu(bale, chat_id, returning=profile["message_count"] > 0)
        return True

    screen_text, markup = screen_for_nav(chat_id, nav)
    present_screen(bale, chat_id, screen_text, markup)
    return True


def handle_callback(bale: BaleClient, callback: dict) -> None:
    callback_id = callback["id"]
    data = callback.get("data", "")
    message = callback.get("message") or {}
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    message_id = message.get("message_id")

    if not chat_id or data == "noop":
        bale.answer_callback_query(callback_id)
        return

    try:
        kind, value = data.split(":", 1)
        if kind == "nav":
            handle_nav(bale, chat_id, value, message_id, callback_id)
            return

        if kind == "menu":
            if value == "open":
                bale.answer_callback_query(callback_id)
                open_settings_menu(bale, chat_id, message_id)
            elif value == "close" and message_id:
                bale.answer_callback_query(callback_id, text="ذخیره شد")
                close_settings_menu(bale, chat_id, message_id)
            elif value == "home":
                handle_nav(bale, chat_id, "home", message_id, callback_id)
            else:
                bale.answer_callback_query(callback_id)
            return

        if kind == "tone" and value in TONE_LABELS:
            update_settings(chat_id, tone=value)
            label = TONE_LABELS[value]
            bale.answer_callback_query(callback_id, text=f"لحن: {label}")
            if message_id:
                update_settings_menu(bale, chat_id, message_id)
            return

        if kind == "gender" and value in GENDER_LABELS:
            update_settings(chat_id, gender=value)
            label = GENDER_LABELS[value]
            bale.answer_callback_query(callback_id, text=f"صدا: {label}")
            if message_id:
                update_settings_menu(bale, chat_id, message_id)
            return

        if kind == "fb":
            if value == "up":
                if record_positive(chat_id):
                    bale.answer_callback_query(callback_id, text="ممنون! یاد گرفتم.")
                else:
                    bale.answer_callback_query(callback_id, text="اول یه سوال بپرس.")
            elif value == "down":
                if record_negative(chat_id):
                    bale.answer_callback_query(
                        callback_id,
                        text="متوجه شدم. دفعه بعد بهتر می‌گم.",
                    )
                else:
                    bale.answer_callback_query(callback_id, text="اول یه سوال بپرس.")
            elif value == "fix":
                set_awaiting_correction(chat_id, True)
                bale.answer_callback_query(callback_id)
                bale.send_message(
                    chat_id,
                    "✏️ اصلاح پاسخ\n"
                    f"{GLASS_LINE}\n"
                    "┊ بنویس دقیقاً چطور باید جواب می‌دادم.",
                    reply_markup=back_inline_keyboard(),
                )
            else:
                bale.answer_callback_query(callback_id)
            return

        bale.answer_callback_query(callback_id)
    except Exception:
        logger.exception("Failed callback for chat %s", chat_id)
        bale.answer_callback_query(callback_id, text="خطا در ذخیره تنظیمات")


def handle_update(bale: BaleClient, ai: GapGPTClient, update: dict) -> None:
    callback = update.get("callback_query")
    if callback:
        handle_callback(bale, callback)
        return

    message = update.get("message") or update.get("edited_message")
    if not message:
        return

    chat_id = message["chat"]["id"]
    text = (message.get("text") or "").strip()
    voice_file_id = extract_voice_file_id(message)
    db.touch_user(chat_id)

    try:
        if voice_file_id:
            process_voice_message(bale, ai, chat_id, voice_file_id)
            return

        if is_start_command(text):
            db.log_interaction(chat_id, "start")
            profile = db.get_user_profile(chat_id)
            send_home_menu(bale, chat_id, returning=profile["message_count"] > 0)
            return

        if is_restart_command(text):
            restart_session(bale, chat_id)
            return

        if is_back_command(text):
            profile = db.get_user_profile(chat_id)
            send_home_menu(bale, chat_id, returning=profile["message_count"] > 0)
            return

        if is_help_command(text):
            present_screen(bale, chat_id, *screen_for_nav(chat_id, "help"))
            return

        if is_settings_command(text):
            db.log_interaction(chat_id, "open_settings")
            open_settings_menu(bale, chat_id)
            return

        if is_profile_command(text):
            db.log_interaction(chat_id, "open_profile")
            present_screen(bale, chat_id, *screen_for_nav(chat_id, "profile"))
            return

        if is_feedback_stats_command(text):
            present_screen(bale, chat_id, *screen_for_nav(chat_id, "learning"))
            return

        if text and handle_main_menu_action(bale, chat_id, text):
            return

        if text and handle_feedback_message(bale, chat_id, text):
            return

        if text and try_handle_reminder(bale, chat_id, text, ai=ai):
            return

        if text:
            process_text_message(bale, ai, chat_id, text)
            return

        bale.send_message(
            chat_id,
            "◇ گفتگو\n"
            f"{GLASS_LINE}\n"
            "┊ ویس بفرست یا متن بنویس.",
            reply_markup=main_inline_keyboard(),
        )
    except RateLimitError:
        logger.exception("STT/API rate limit for chat %s", chat_id)
        bale.send_message(
            chat_id,
            "⚠️ سرویس تبدیل ویس به متن موقتاً شلوغ است.\n"
            "لطفاً ۱۵ ثانیه صبر کنید و دوباره ویس بفرستید.",
            reply_markup=main_inline_keyboard(),
        )
    except TTSFailedError:
        logger.exception("All TTS models failed for chat %s", chat_id)
        bale.send_message(
            chat_id,
            "⚠️ سرویس تبدیل متن به گفتار موقتاً در دسترس نیست.\n"
            "لطفاً ۱۵ ثانیه صبر کنید و دوباره تلاش کنید.",
            reply_markup=main_inline_keyboard(),
        )
    except Exception:
        logger.exception("Failed to handle message from chat %s", chat_id)
        db.log_interaction(chat_id, "error", text[:120])
        bale.send_message(
            chat_id,
            "⚠️ خطای موقت در پردازش درخواست.\n"
            "لطفاً چند لحظه بعد دوباره تلاش کنید.",
            reply_markup=main_inline_keyboard(),
        )


def run() -> None:
    acquire_single_instance_lock()
    load_dotenv()
    db.init_db()
    bale, ai = get_clients()
    start_reminder_scheduler(bale, ai)
    bale.delete_webhook()
    logger.info(
        "Voice agent started (db=%s, chat=%s, stt=%s, tts=%s). Listening...",
        db.db_path(),
        ai.chat_model,
        ",".join(ai.stt_models),
        ",".join(ai.tts_models),
    )

    offset: int | None = None
    pending = bale.get_updates(offset=-1, limit=1)
    if pending:
        offset = pending[-1]["update_id"] + 1
        logger.info("Skipped %s pending update(s), starting from offset %s", len(pending), offset)

    while True:
        updates = bale.get_updates(offset=offset, timeout=30)
        for update in updates:
            offset = update["update_id"] + 1
            handle_update(bale, ai, update)


if __name__ == "__main__":
    run()
