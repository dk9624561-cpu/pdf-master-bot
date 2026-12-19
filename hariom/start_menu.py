from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import ContextTypes
from auth import auth, notify_owner_new_user


async def animated_start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    referred_by = None
    if context.args and context.args[0].startswith("ref_"):
        try:
            referred_by = int(context.args[0].replace("ref_", ""))
        except ValueError:
            pass

    is_new = await auth.register_user(user.id, user.first_name, user.username or "N/A", referred_by)
    if is_new:
        await notify_owner_new_user(context.bot, user)

    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🎛️ Layout", callback_data="show_layout"),
            InlineKeyboardButton("📖 Help", callback_data="show_help"),
        ],
        [
            InlineKeyboardButton("💎 Plans", callback_data="show_plans_info"),
            InlineKeyboardButton("🎁 Refer & Earn", callback_data="show_refer"),
        ],
    ])
    text = (
        f"🚀 <b>Namaste {user.first_name}!</b>\n\n"
        "<blockquote>PDF slides bhejo, main unko <b>4-in-1 printable A4 sheets</b> me convert kar dunga (up to 2GB files supported!).\n\n"
        "Use /layout to change layout or /help for all commands.</blockquote>"
    )
    if update.message:
        await update.message.reply_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    elif update.callback_query:
        await update.callback_query.message.reply_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
