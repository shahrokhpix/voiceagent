import json
import logging
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger("voiceagent")

DATA_DIR = Path(__file__).resolve().parent / "data"
DEFAULT_DB_PATH = DATA_DIR / "voiceagent.db"
LEGACY_SETTINGS = DATA_DIR / "settings.json"
LEGACY_HISTORY = DATA_DIR / "history.json"
LEGACY_FEEDBACK = DATA_DIR / "feedback.json"

MAX_HISTORY_MESSAGES = 12
MAX_NOTES = 12
MAX_LIKES = 6
MAX_DISLIKES = 6
MAX_CORRECTIONS = 8

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS users (
    chat_id INTEGER PRIMARY KEY,
    tone TEXT NOT NULL DEFAULT 'casual',
    gender TEXT NOT NULL DEFAULT 'female',
    settings_menu_message_id INTEGER,
    awaiting_correction INTEGER NOT NULL DEFAULT 0,
    message_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(chat_id) REFERENCES users(chat_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_chat
    ON chat_messages(chat_id, id DESC);

CREATE TABLE IF NOT EXISTS last_turns (
    chat_id INTEGER PRIMARY KEY,
    user_text TEXT NOT NULL,
    assistant_text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(chat_id) REFERENCES users(chat_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS learning_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(chat_id) REFERENCES users(chat_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_learning_notes_chat
    ON learning_notes(chat_id, id DESC);

CREATE TABLE IF NOT EXISTS feedback_positive (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    user_text TEXT NOT NULL,
    assistant_text TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY(chat_id) REFERENCES users(chat_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS feedback_negative (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    user_text TEXT NOT NULL,
    assistant_text TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY(chat_id) REFERENCES users(chat_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS feedback_corrections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    user_text TEXT NOT NULL,
    bad_reply TEXT NOT NULL,
    good_reply TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(chat_id) REFERENCES users(chat_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS interaction_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER,
    event_type TEXT NOT NULL,
    detail TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_interaction_log_chat
    ON interaction_log(chat_id, id DESC);

CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    message TEXT NOT NULL,
    remind_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    source_text TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    sent_at TEXT,
    FOREIGN KEY(chat_id) REFERENCES users(chat_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_reminders_due
    ON reminders(status, remind_at);
"""


def db_path() -> Path:
    custom = os.getenv("DATABASE_PATH", "").strip()
    return Path(custom) if custom else DEFAULT_DB_PATH


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect():
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
    migrate_legacy_json()
    logger.info("Database ready at %s", db_path())


def _ensure_user(conn: sqlite3.Connection, chat_id: int) -> None:
    row = conn.execute(
        "SELECT chat_id FROM users WHERE chat_id = ?",
        (chat_id,),
    ).fetchone()
    if row:
        return
    now = _now()
    conn.execute(
        """
        INSERT INTO users (chat_id, created_at, updated_at)
        VALUES (?, ?, ?)
        """,
        (chat_id, now, now),
    )


def touch_user(chat_id: int) -> None:
    with connect() as conn:
        _ensure_user(conn, chat_id)
        conn.execute(
            """
            UPDATE users
            SET message_count = message_count + 1, updated_at = ?
            WHERE chat_id = ?
            """,
            (_now(), chat_id),
        )


def log_interaction(chat_id: int | None, event_type: str, detail: str = "") -> None:
    with connect() as conn:
        if chat_id is not None:
            _ensure_user(conn, chat_id)
        conn.execute(
            """
            INSERT INTO interaction_log (chat_id, event_type, detail, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (chat_id, event_type, detail[:500], _now()),
        )


def get_user_row(chat_id: int) -> sqlite3.Row:
    with connect() as conn:
        _ensure_user(conn, chat_id)
        return conn.execute(
            "SELECT * FROM users WHERE chat_id = ?",
            (chat_id,),
        ).fetchone()


def update_user(chat_id: int, **fields) -> dict:
    allowed = {
        "tone",
        "gender",
        "settings_menu_message_id",
        "awaiting_correction",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return dict(get_user_row(chat_id))

    updates["updated_at"] = _now()
    columns = ", ".join(f"{key} = ?" for key in updates)
    values = list(updates.values()) + [chat_id]

    with connect() as conn:
        _ensure_user(conn, chat_id)
        conn.execute(f"UPDATE users SET {columns} WHERE chat_id = ?", values)
        row = conn.execute(
            "SELECT * FROM users WHERE chat_id = ?",
            (chat_id,),
        ).fetchone()
    return dict(row)


def get_history(chat_id: int, limit: int = MAX_HISTORY_MESSAGES) -> list[dict]:
    with connect() as conn:
        _ensure_user(conn, chat_id)
        rows = conn.execute(
            """
            SELECT role, content FROM chat_messages
            WHERE chat_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (chat_id, limit),
        ).fetchall()
    rows = list(reversed(rows))
    return [{"role": row["role"], "content": row["content"]} for row in rows]


def append_history(chat_id: int, user_text: str, assistant_text: str) -> None:
    now = _now()
    with connect() as conn:
        _ensure_user(conn, chat_id)
        conn.execute(
            """
            INSERT INTO chat_messages (chat_id, role, content, created_at)
            VALUES (?, 'user', ?, ?), (?, 'assistant', ?, ?)
            """,
            (chat_id, user_text, now, chat_id, assistant_text, now),
        )
        conn.execute(
            "UPDATE users SET updated_at = ? WHERE chat_id = ?",
            (now, chat_id),
        )


def save_last_turn(chat_id: int, user_text: str, assistant_text: str) -> None:
    now = _now()
    with connect() as conn:
        _ensure_user(conn, chat_id)
        conn.execute(
            """
            INSERT INTO last_turns (chat_id, user_text, assistant_text, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                user_text = excluded.user_text,
                assistant_text = excluded.assistant_text,
                created_at = excluded.created_at
            """,
            (chat_id, user_text, assistant_text, now),
        )
        conn.execute(
            "UPDATE users SET awaiting_correction = 0, updated_at = ? WHERE chat_id = ?",
            (now, chat_id),
        )


def get_last_turn(chat_id: int) -> dict | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT user_text, assistant_text, created_at FROM last_turns WHERE chat_id = ?",
            (chat_id,),
        ).fetchone()
    if not row:
        return None
    return {
        "user": row["user_text"],
        "assistant": row["assistant_text"],
        "at": row["created_at"],
    }


def _trim_table(conn: sqlite3.Connection, table: str, chat_id: int, limit: int) -> None:
    conn.execute(
        f"""
        DELETE FROM {table}
        WHERE chat_id = ? AND id NOT IN (
            SELECT id FROM {table}
            WHERE chat_id = ?
            ORDER BY id DESC
            LIMIT ?
        )
        """,
        (chat_id, chat_id, limit),
    )


def _add_note(conn: sqlite3.Connection, chat_id: int, note: str) -> None:
    note = note.strip()
    if not note:
        return
    exists = conn.execute(
        "SELECT 1 FROM learning_notes WHERE chat_id = ? AND note = ?",
        (chat_id, note),
    ).fetchone()
    if exists:
        return
    conn.execute(
        "INSERT INTO learning_notes (chat_id, note, created_at) VALUES (?, ?, ?)",
        (chat_id, note, _now()),
    )
    _trim_table(conn, "learning_notes", chat_id, MAX_NOTES)


def record_positive(chat_id: int, reason: str = "") -> bool:
    turn = get_last_turn(chat_id)
    if not turn:
        return False
    with connect() as conn:
        _ensure_user(conn, chat_id)
        conn.execute(
            """
            INSERT INTO feedback_positive
            (chat_id, user_text, assistant_text, reason, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (chat_id, turn["user"], turn["assistant"], reason, _now()),
        )
        _trim_table(conn, "feedback_positive", chat_id, MAX_LIKES)
        if reason:
            _add_note(conn, chat_id, f"کاربر خوشش آمد وقتی: {reason}")
        else:
            _add_note(conn, chat_id, "پاسخ‌های مشابه آخرین نمونه خوب را ادامه بده")
        conn.execute(
            "UPDATE users SET awaiting_correction = 0, updated_at = ? WHERE chat_id = ?",
            (_now(), chat_id),
        )
    log_interaction(chat_id, "feedback_positive", reason[:120])
    return True


def record_negative(chat_id: int, reason: str = "") -> bool:
    turn = get_last_turn(chat_id)
    if not turn:
        return False
    with connect() as conn:
        _ensure_user(conn, chat_id)
        conn.execute(
            """
            INSERT INTO feedback_negative
            (chat_id, user_text, assistant_text, reason, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (chat_id, turn["user"], turn["assistant"], reason, _now()),
        )
        _trim_table(conn, "feedback_negative", chat_id, MAX_DISLIKES)
        if reason:
            _add_note(conn, chat_id, f"اجتناب کن از: {reason}")
        else:
            _add_note(conn, chat_id, "از سبک آخرین پاسخ بد دوری کن")
        conn.execute(
            "UPDATE users SET awaiting_correction = 0, updated_at = ? WHERE chat_id = ?",
            (_now(), chat_id),
        )
    log_interaction(chat_id, "feedback_negative", reason[:120])
    return True


def record_correction(chat_id: int, correction_text: str) -> bool:
    turn = get_last_turn(chat_id)
    if not turn or not correction_text.strip():
        return False
    correction = correction_text.strip()
    with connect() as conn:
        _ensure_user(conn, chat_id)
        conn.execute(
            """
            INSERT INTO feedback_corrections
            (chat_id, user_text, bad_reply, good_reply, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (chat_id, turn["user"], turn["assistant"], correction, _now()),
        )
        _trim_table(conn, "feedback_corrections", chat_id, MAX_CORRECTIONS)
        _add_note(
            conn,
            chat_id,
            f"برای سوال‌های مشابه «{turn['user'][:60]}» بهتر بگو: {correction[:200]}",
        )
        conn.execute(
            "UPDATE users SET awaiting_correction = 0, updated_at = ? WHERE chat_id = ?",
            (_now(), chat_id),
        )
    log_interaction(chat_id, "feedback_correction", correction[:120])
    return True


def build_learning_context(chat_id: int) -> str:
    with connect() as conn:
        notes = conn.execute(
            """
            SELECT note FROM learning_notes
            WHERE chat_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (chat_id, MAX_NOTES),
        ).fetchall()
        corrections = conn.execute(
            """
            SELECT user_text, bad_reply, good_reply FROM feedback_corrections
            WHERE chat_id = ?
            ORDER BY id DESC
            LIMIT 4
            """,
            (chat_id,),
        ).fetchall()
        likes = conn.execute(
            """
            SELECT user_text, assistant_text FROM feedback_positive
            WHERE chat_id = ?
            ORDER BY id DESC
            LIMIT 2
            """,
            (chat_id,),
        ).fetchall()
        dislikes = conn.execute(
            """
            SELECT user_text, assistant_text, reason FROM feedback_negative
            WHERE chat_id = ?
            ORDER BY id DESC
            LIMIT 2
            """,
            (chat_id,),
        ).fetchall()

    parts: list[str] = []
    if notes:
        parts.append("## یادگیری از بازخورد این کاربر")
        for row in reversed(notes):
            parts.append(f"- {row['note']}")

    if corrections:
        parts.append("## اصلاحات قبلی (حتماً رعایت کن)")
        for row in corrections:
            parts.append(
                f"- سوال: «{row['user_text']}» | قبلاً بد گفتی: «{row['bad_reply'][:120]}» "
                f"| درست: «{row['good_reply'][:160]}»"
            )

    if likes:
        parts.append("## نمونه پاسخ‌های خوب برای این کاربر")
        for row in likes:
            parts.append(
                f"- سوال: «{row['user_text']}» → پاسخ خوب: «{row['assistant_text'][:160]}»"
            )

    if dislikes:
        parts.append("## از این سبک پاسخ دوری کن")
        for row in dislikes:
            reason = f" ({row['reason']})" if row["reason"] else ""
            parts.append(
                f"- سوال: «{row['user_text']}» → پاسخ نامطلوب: «{row['assistant_text'][:120]}»{reason}"
            )

    return "\n".join(parts)


def feedback_summary(chat_id: int) -> str:
    with connect() as conn:
        notes = conn.execute(
            "SELECT COUNT(*) AS c FROM learning_notes WHERE chat_id = ?",
            (chat_id,),
        ).fetchone()["c"]
        likes = conn.execute(
            "SELECT COUNT(*) AS c FROM feedback_positive WHERE chat_id = ?",
            (chat_id,),
        ).fetchone()["c"]
        dislikes = conn.execute(
            "SELECT COUNT(*) AS c FROM feedback_negative WHERE chat_id = ?",
            (chat_id,),
        ).fetchone()["c"]
        corrections = conn.execute(
            "SELECT COUNT(*) AS c FROM feedback_corrections WHERE chat_id = ?",
            (chat_id,),
        ).fetchone()["c"]
    return (
        f"یادگیری: {notes} ترجیح | "
        f"{likes} مثبت | {dislikes} منفی | {corrections} اصلاح"
    )


def get_user_profile(chat_id: int) -> dict:
    row = get_user_row(chat_id)
    with connect() as conn:
        total_messages = conn.execute(
            "SELECT COUNT(*) AS c FROM chat_messages WHERE chat_id = ?",
            (chat_id,),
        ).fetchone()["c"]
    return {
        "chat_id": chat_id,
        "tone": row["tone"],
        "gender": row["gender"],
        "message_count": row["message_count"],
        "total_messages": total_messages,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def migrate_legacy_json() -> None:
    if not LEGACY_SETTINGS.exists() and not LEGACY_HISTORY.exists() and not LEGACY_FEEDBACK.exists():
        return

    with connect() as conn:
        count = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        if count > 0:
            return

        logger.info("Migrating legacy JSON data into SQLite database")

        if LEGACY_SETTINGS.exists():
            settings = json.loads(LEGACY_SETTINGS.read_text(encoding="utf-8"))
            for chat_id_str, data in settings.items():
                chat_id = int(chat_id_str)
                now = _now()
                conn.execute(
                    """
                    INSERT INTO users (
                        chat_id, tone, gender, settings_menu_message_id,
                        awaiting_correction, message_count, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, 0, 0, ?, ?)
                    """,
                    (
                        chat_id,
                        data.get("tone", "casual"),
                        data.get("gender", "female"),
                        data.get("settings_menu_message_id"),
                        now,
                        now,
                    ),
                )

        if LEGACY_HISTORY.exists():
            history = json.loads(LEGACY_HISTORY.read_text(encoding="utf-8"))
            for chat_id_str, messages in history.items():
                chat_id = int(chat_id_str)
                _ensure_user(conn, chat_id)
                for item in messages:
                    conn.execute(
                        """
                        INSERT INTO chat_messages (chat_id, role, content, created_at)
                        VALUES (?, ?, ?, ?)
                        """,
                        (chat_id, item["role"], item["content"], _now()),
                    )

        if LEGACY_FEEDBACK.exists():
            feedback = json.loads(LEGACY_FEEDBACK.read_text(encoding="utf-8"))
            for chat_id_str, bucket in feedback.items():
                chat_id = int(chat_id_str)
                _ensure_user(conn, chat_id)
                if bucket.get("awaiting_correction"):
                    conn.execute(
                        "UPDATE users SET awaiting_correction = 1 WHERE chat_id = ?",
                        (chat_id,),
                    )
                turn = bucket.get("last_turn")
                if turn:
                    conn.execute(
                        """
                        INSERT INTO last_turns (chat_id, user_text, assistant_text, created_at)
                        VALUES (?, ?, ?, ?)
                        """,
                        (chat_id, turn["user"], turn["assistant"], turn.get("at", _now())),
                    )
                for note in bucket.get("notes", []):
                    conn.execute(
                        "INSERT INTO learning_notes (chat_id, note, created_at) VALUES (?, ?, ?)",
                        (chat_id, note, _now()),
                    )
                for item in bucket.get("likes", []):
                    conn.execute(
                        """
                        INSERT INTO feedback_positive
                        (chat_id, user_text, assistant_text, reason, created_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            chat_id,
                            item["user"],
                            item["assistant"],
                            item.get("reason", ""),
                            item.get("at", _now()),
                        ),
                    )
                for item in bucket.get("dislikes", []):
                    conn.execute(
                        """
                        INSERT INTO feedback_negative
                        (chat_id, user_text, assistant_text, reason, created_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            chat_id,
                            item["user"],
                            item["assistant"],
                            item.get("reason", ""),
                            item.get("at", _now()),
                        ),
                    )
                for item in bucket.get("corrections", []):
                    conn.execute(
                        """
                        INSERT INTO feedback_corrections
                        (chat_id, user_text, bad_reply, good_reply, created_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            chat_id,
                            item["user"],
                            item["bad"],
                            item["good"],
                            item.get("at", _now()),
                        ),
                    )

    logger.info("Legacy JSON migration completed")


MAX_REMINDERS_PER_USER = 30


def create_reminder(
    chat_id: int,
    message: str,
    remind_at_utc: datetime,
    source_text: str = "",
) -> int:
    now = _now()
    remind_iso = remind_at_utc.astimezone(timezone.utc).isoformat()
    with connect() as conn:
        _ensure_user(conn, chat_id)
        pending = conn.execute(
            "SELECT COUNT(*) AS c FROM reminders WHERE chat_id = ? AND status = 'pending'",
            (chat_id,),
        ).fetchone()["c"]
        if pending >= MAX_REMINDERS_PER_USER:
            raise ValueError("حداکثر یادآوری فعال پر شده است")

        cursor = conn.execute(
            """
            INSERT INTO reminders
            (chat_id, message, remind_at, status, source_text, created_at)
            VALUES (?, ?, ?, 'pending', ?, ?)
            """,
            (chat_id, message.strip(), remind_iso, source_text[:500], now),
        )
        return int(cursor.lastrowid)


def get_pending_reminders(chat_id: int) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT id, message, remind_at, source_text, created_at
            FROM reminders
            WHERE chat_id = ? AND status = 'pending'
            ORDER BY remind_at ASC
            """,
            (chat_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def cancel_reminder(chat_id: int, reminder_id: int) -> bool:
    with connect() as conn:
        cursor = conn.execute(
            """
            UPDATE reminders
            SET status = 'cancelled'
            WHERE id = ? AND chat_id = ? AND status = 'pending'
            """,
            (reminder_id, chat_id),
        )
        return cursor.rowcount > 0


def cancel_all_reminders(chat_id: int) -> int:
    with connect() as conn:
        cursor = conn.execute(
            """
            UPDATE reminders
            SET status = 'cancelled'
            WHERE chat_id = ? AND status = 'pending'
            """,
            (chat_id,),
        )
        return cursor.rowcount


def get_due_reminders(limit: int = 50) -> list[dict]:
    now_iso = datetime.now(timezone.utc).isoformat()
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT id, chat_id, message, remind_at, source_text
            FROM reminders
            WHERE status = 'pending' AND remind_at <= ?
            ORDER BY remind_at ASC
            LIMIT ?
            """,
            (now_iso, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def mark_reminder_sent(reminder_id: int) -> None:
    with connect() as conn:
        conn.execute(
            """
            UPDATE reminders
            SET status = 'sent', sent_at = ?
            WHERE id = ? AND status = 'pending'
            """,
            (_now(), reminder_id),
        )

