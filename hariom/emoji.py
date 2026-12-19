from telegram import InlineKeyboardButton

EMOJI_PDF = "📄"
EMOJI_FOLDER = "📁"
EMOJI_DOWNLOAD = "📥"
EMOJI_UPLOAD = "📤"
EMOJI_FILE = "📑"
EMOJI_ROCKET = "🚀"
EMOJI_FIRE = "🔥"
EMOJI_STAR = "⭐"
EMOJI_CROWN = "👑"
EMOJI_SHIELD = "🛡️"
EMOJI_MONEY = "💰"
EMOJI_CHECK = "✅"
EMOJI_CROSS = "❌"
EMOJI_WARNING = "⚠️"
EMOJI_INFO = "ℹ️"
EMOJI_LOCK = "🔐"
EMOJI_HOME = "🏠"
EMOJI_BACK = "🔙"
EMOJI_SETTINGS = "⚙️"
EMOJI_SEARCH = "🔍"
EMOJI_USER = "👤"
EMOJI_TRASH = "🗑️"
EMOJI_EDIT = "✏️"


def em(emoji_id: str, fallback: str = "") -> str:
    if emoji_id and str(emoji_id).isdigit():
        return f'<tg-emoji emoji-id="{emoji_id}">{fallback or "✨"}</tg-emoji>'
    return fallback or emoji_id or ""


def ptb_btn(text: str, callback_data: str, emoji_id: str = None, fallback: str = "") -> InlineKeyboardButton:
    prefix = fallback or (emoji_id if emoji_id and not str(emoji_id).isdigit() else "")
    label = f"{prefix} {text}".strip() if prefix else text
    return InlineKeyboardButton(label, callback_data=callback_data)
