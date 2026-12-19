from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import ContextTypes
from auth import auth


async def refer_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    me = await context.bot.get_me()
    ref_count = await auth.get_referral_count(user.id)
    wallet = await auth.get_wallet(user.id)
    ref_link = f"https://t.me/{me.username}?start=ref_{user.id}"
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("💰 My Wallet", callback_data="show_wallet"),
            InlineKeyboardButton("📋 Copy Link", callback_data=f"copy_ref_{user.id}"),
        ]
    ])
    text = (
        "🎁 <b>REFER & EARN</b>\n\n"
        f"<blockquote>👥 Total Referrals: <b>{ref_count}</b>\n"
        f"💰 Wallet Balance: <b>₹{wallet}</b>\n"
        f"🔗 Link: <code>{ref_link}</code></blockquote>"
    )
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.message.reply_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    else:
        await update.message.reply_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)


async def refer_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query.data == "show_wallet":
        wallet = await auth.get_wallet(query.from_user.id)
        await query.answer(f"💰 Wallet Balance: ₹{wallet}", show_alert=True)
    elif query.data.startswith("copy_ref_"):
        me = await context.bot.get_me()
        uid = query.data.replace("copy_ref_", "")
        await query.answer("Link niche bhej diya hai!")
        await query.message.reply_text(f"<code>https://t.me/{me.username}?start=ref_{uid}</code>", parse_mode=ParseMode.HTML)
