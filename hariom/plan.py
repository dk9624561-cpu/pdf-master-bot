from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes


async def plan_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "💎 <b>PREMIUM PLANS</b>\n\n"
        "<blockquote>• 1 Month — ₹49\n"
        "• 3 Months — ₹129\n"
        "• 1 Year — ₹399\n"
        "• Lifetime — Contact Owner</blockquote>\n"
        "Unlimited 4-in-1 / 2-in-1 / 6-in-1 conversion (up to 2GB!) aur saare PDF tools."
    )
    if update.callback_query:
        await update.callback_query.message.reply_text(text, parse_mode=ParseMode.HTML)
    else:
        await update.message.reply_text(text, parse_mode=ParseMode.HTML)
