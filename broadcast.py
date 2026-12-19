import json
from datetime import datetime
from pathlib import Path
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import ContextTypes
from auth import auth, get_owner_only_msg

HISTORY_FILE = Path(__file__).parent / "broadcast_history.json"


def _load_history() -> list:
    if HISTORY_FILE.exists():
        try:
            return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return []


def _save_history(items: list):
    HISTORY_FILE.write_text(json.dumps(items[-50:], indent=2, ensure_ascii=False), encoding="utf-8")


async def _do_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE, target_all: bool):
    if not auth.is_owner(update.effective_user.id):
        return await update.message.reply_text(get_owner_only_msg(), parse_mode=ParseMode.HTML)

    text = " ".join(context.args) if context.args else ""
    reply = update.message.reply_to_message
    if not text and not reply:
        cmd = "/broadcastall" if target_all else "/broadcast"
        return await update.message.reply_text(
            f"⚠️ Usage: <code>{cmd} message</code> ya kisi message par reply karke <code>{cmd}</code> bhejein.",
            parse_mode=ParseMode.HTML,
        )

    if target_all:
        user_ids = await auth.get_all_user_ids()
    else:
        auth_users = await auth.get_all_auth_users()
        user_ids = [int(u["user_id"]) for u in auth_users]

    context.user_data["pending_bc"] = {
        "target_all": target_all,
        "text": text,
        "reply_msg_id": reply.message_id if reply else None,
        "chat_id": update.effective_chat.id,
        "user_ids": user_ids,
    }
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Send Broadcast", callback_data="bc_confirm"),
            InlineKeyboardButton("❌ Cancel", callback_data="bc_cancel"),
        ]
    ])
    scope = "ALL Users" if target_all else "Authorized Users"
    await update.message.reply_text(
        f"📢 <b>Broadcast Preview</b>\n<blockquote>Target: {scope} ({len(user_ids)} users)</blockquote>",
        reply_markup=kb,
        parse_mode=ParseMode.HTML,
    )


async def broadcast_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _do_broadcast(update, context, target_all=False)


async def broadcast_all_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _do_broadcast(update, context, target_all=True)


async def broadcast_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not auth.is_owner(query.from_user.id):
        return await query.answer("Owner only!", show_alert=True)

    if query.data == "bc_cancel":
        context.user_data.pop("pending_bc", None)
        await query.answer("Cancelled")
        return await query.edit_message_text("❌ Broadcast cancel ho gaya.")

    if query.data == "bc_confirm":
        data = context.user_data.pop("pending_bc", None)
        if not data:
            return await query.answer("Koi pending broadcast nahi hai.", show_alert=True)
        await query.answer("Sending...")
        sent = 0
        failed = 0
        for uid in data["user_ids"]:
            try:
                if data["reply_msg_id"]:
                    await context.bot.copy_message(uid, data["chat_id"], data["reply_msg_id"])
                else:
                    await context.bot.send_message(uid, data["text"])
                sent += 1
            except Exception:
                failed += 1
        hist = _load_history()
        hist.append({
            "time": datetime.now().strftime("%d-%m-%Y %H:%M"),
            "scope": "all" if data["target_all"] else "auth",
            "sent": sent,
            "failed": failed,
            "preview": (data["text"] or "[media/reply]")[:60],
        })
        _save_history(hist)
        await query.edit_message_text(
            f"✅ <b>Broadcast Complete!</b>\n<blockquote>Sent: {sent}\nFailed: {failed}</blockquote>",
            parse_mode=ParseMode.HTML,
        )


async def authusers_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not auth.is_owner(update.effective_user.id):
        return await update.message.reply_text(get_owner_only_msg(), parse_mode=ParseMode.HTML)
    users = await auth.get_all_auth_users()
    if not users:
        return await update.message.reply_text("ℹ️ Koi authorized user nahi hai.")
    lines = []
    for i, u in enumerate(users, 1):
        exp = u.get("expiry_date")
        exp_str = datetime.fromisoformat(exp).strftime("%d-%m-%Y") if exp else "Lifetime"
        lines.append(f"{i}. <code>{u['user_id']}</code> — {u.get('name', 'User')} ({exp_str})")
    await update.message.reply_text(
        f"👥 <b>Authorized Users ({len(users)})</b>\n<blockquote>" + "\n".join(lines[:50]) + "</blockquote>",
        parse_mode=ParseMode.HTML,
    )


async def broadcast_history_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not auth.is_owner(update.effective_user.id):
        return await update.message.reply_text(get_owner_only_msg(), parse_mode=ParseMode.HTML)
    hist = _load_history()
    if not hist:
        return await update.message.reply_text("ℹ️ Abhi tak koi broadcast history nahi hai.")
    lines = [f"• {h['time']} [{h['scope']}] — ✅ {h['sent']} / ❌ {h['failed']}: {h['preview']}" for h in hist[-10:]]
    await update.message.reply_text(
        "📊 <b>Broadcast History</b>\n<blockquote>" + "\n".join(lines) + "</blockquote>",
        parse_mode=ParseMode.HTML,
    )
