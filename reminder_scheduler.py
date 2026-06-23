import logging
import threading
import time

import db
from assistant import (
    build_tts_instructions,
    get_tts_speed,
    get_tts_voice,
    optimize_for_tts,
)
from bale_client import BaleClient
from gapgpt_client import GapGPTClient
from language_detect import detect_speech_profile
from main_keyboard import main_inline_keyboard
from reminders import format_tehran_from_iso
from user_settings import get_settings

logger = logging.getLogger("voiceagent")

CHECK_INTERVAL_SEC = 20


def _reminder_speech(reminder: dict) -> str:
    message = reminder["message"].strip()
    speech_profile = detect_speech_profile(message)
    return optimize_for_tts(f"یادآوری. {message}", speech_profile)


def _send_reminder_voice(
    bale: BaleClient,
    ai: GapGPTClient,
    chat_id: int,
    speech: str,
) -> bool:
    settings = get_settings(chat_id)
    speech_profile = detect_speech_profile(speech)
    voice_path = ai.text_to_voice_ogg(
        speech,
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
        bale.send_voice(chat_id, voice_path)
        logger.info("Reminder voice sent to chat %s", chat_id)
        return True
    except Exception:
        logger.exception("Reminder send_voice failed for chat %s", chat_id)
        return False
    finally:
        voice_path.unlink(missing_ok=True)


def _send_reminder(bale: BaleClient, ai: GapGPTClient, reminder: dict) -> None:
    chat_id = reminder["chat_id"]
    when = format_tehran_from_iso(reminder["remind_at"])
    speech = _reminder_speech(reminder)
    text = (
        "⏰ یادآوری Voice Agent\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📝 {reminder['message']}\n"
        f"🕐 زمان (تهران): {when}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━"
    )

    voice_ok = _send_reminder_voice(bale, ai, chat_id, speech)
    if not voice_ok:
        bale.send_message(chat_id, f"🔊 {speech}")

    bale.send_message(chat_id, text, reply_markup=main_inline_keyboard())
    db.mark_reminder_sent(reminder["id"])
    db.log_interaction(chat_id, "reminder_sent", f"#{reminder['id']}")
    logger.info(
        "Sent reminder #%s to chat %s (voice=%s)",
        reminder["id"],
        chat_id,
        voice_ok,
    )


def _scheduler_loop(bale: BaleClient, ai: GapGPTClient) -> None:
    logger.info("Reminder scheduler started (Tehran timezone, interval=%ss)", CHECK_INTERVAL_SEC)
    while True:
        try:
            for reminder in db.get_due_reminders():
                try:
                    _send_reminder(bale, ai, reminder)
                except Exception:
                    logger.exception(
                        "Failed to send reminder #%s to chat %s",
                        reminder["id"],
                        reminder["chat_id"],
                    )
        except Exception:
            logger.exception("Reminder scheduler tick failed")
        time.sleep(CHECK_INTERVAL_SEC)


def start_reminder_scheduler(bale: BaleClient, ai: GapGPTClient) -> threading.Thread:
    thread = threading.Thread(
        target=_scheduler_loop,
        args=(bale, ai),
        name="reminder-scheduler",
        daemon=True,
    )
    thread.start()
    return thread
