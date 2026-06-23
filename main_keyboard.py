"""Backward-compatible re-exports — prefer `ui` package for new code."""

from ui.copy import welcome_message
from ui.keyboards import (
    BUTTONS,
    back_inline_keyboard,
    is_menu_action,
    main_inline_keyboard,
    main_reply_keyboard,
    remove_reply_keyboard,
)

MAIN_MENU_BUTTONS = BUTTONS

is_main_menu_action = is_menu_action

__all__ = [
    "MAIN_MENU_BUTTONS",
    "back_inline_keyboard",
    "is_main_menu_action",
    "main_inline_keyboard",
    "main_reply_keyboard",
    "remove_reply_keyboard",
    "welcome_message",
]
