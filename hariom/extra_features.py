import asyncio
from pathlib import Path
import fitz
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import ContextTypes
from auth import auth
from hariom.tg_files import download_tg_file, upload_tg_file


async def set_lang_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🇮🇳 Hinglish", callback_data="lang_hinglish"),
            InlineKeyboardButton("🇬🇧 English", callback_data="lang_english"),
            InlineKeyboardButton("🇮🇳 हिंदी", callback_data="lang_hindi"),
        ]
    ])
    await update.message.reply_text("🌐 <b>Language chunein:</b>", reply_markup=kb, parse_mode=ParseMode.HTML)


async def lang_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    lang = query.data.replace("lang_", "")
    context.user_data["lang"] = lang
    await query.answer(f"Language set: {lang}")
    await query.edit_message_text(f"✅ Language set to <b>{lang}</b>.", parse_mode=ParseMode.HTML)


async def feedback_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting_for_feedback"] = True
    await update.message.reply_text("📩 Apna feedback ya suggestion likh kar bhejein:")


async def handle_feedback_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not context.user_data.get("waiting_for_feedback"):
        return False
    context.user_data["waiting_for_feedback"] = False
    msg = update.message.text or ""
    if auth.owner_id:
        try:
            u = update.effective_user
            await context.bot.send_message(
                auth.owner_id,
                f"📩 <b>Feedback</b> from {u.first_name} (<code>{u.id}</code>):\n<blockquote>{msg}</blockquote>",
                parse_mode=ParseMode.HTML,
            )
        except Exception:
            pass
    await update.message.reply_text("✅ Dhanyawad! Aapka feedback owner ko bhej diya gaya hai.")
    return True


async def privacy_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🛡️ <b>Privacy Policy</b>\n"
        "<blockquote>Aapki bheji gayi files sirf conversion ke liye temporarily save hoti hain aur kaam complete hote hi automatically delete kar di jaati hain.</blockquote>",
        parse_mode=ParseMode.HTML,
    )


async def lock_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("last_pdf"):
        return await update.message.reply_text("⚠️ Pehle ek PDF send karein, phir /lock use karein.")
    context.user_data["waiting_for_lock_pwd"] = True
    await update.message.reply_text("🔐 PDF lock karne ke liye password bhejein:")


def _lock_sync(in_path: str, out_path: str, pwd: str):
    doc = fitz.open(in_path)
    doc.save(out_path, encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw=pwd, user_pw=pwd, deflate=True, garbage=3)
    doc.close()


async def process_pdf_lock(update: Update, context: ContextTypes.DEFAULT_TYPE, doc, temp_dir: Path, password: str):
    status = await update.message.reply_text("🔐 <b>Locking PDF...</b>", parse_mode=ParseMode.HTML)
    uid = update.effective_user.id
    stem = Path(doc.file_name or "document.pdf").stem
    in_path = temp_dir / f"lock_{uid}_{doc.file_id}.pdf"
    out_path = temp_dir / f"{stem}_locked.pdf"
    meta = context.user_data.get("last_pdf_meta") or {}
    try:
        await download_tg_file(
            context.bot,
            doc,
            in_path,
            chat_id=meta.get("chat_id", update.effective_chat.id),
            message_id=meta.get("message_id"),
            status_msg=status,
        )
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _lock_sync, str(in_path), str(out_path), password)
        await upload_tg_file(
            context.bot,
            update.effective_chat.id,
            out_path,
            filename=out_path.name,
            caption="🔐 PDF locked!",
            parse_mode=None,
            reply_to_message_id=update.message.message_id,
            status_msg=status,
        )
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        for p in (in_path, out_path):
            if p.exists():
                p.unlink()


async def unlock_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("last_pdf"):
        return await update.message.reply_text("⚠️ Pehle ek locked PDF send karein, phir /unlock use karein.")
    context.user_data["waiting_for_unlock_pwd"] = True
    await update.message.reply_text("🔓 PDF unlock karne ke liye password bhejein:")


def _unlock_sync(in_path: str, out_path: str, pwd: str):
    doc = fitz.open(in_path)
    if doc.is_encrypted and not doc.authenticate(pwd):
        doc.close()
        raise ValueError("Galat password!")
    doc.save(out_path, deflate=True, garbage=3)
    doc.close()


async def process_pdf_unlock(update: Update, context: ContextTypes.DEFAULT_TYPE, doc, temp_dir: Path, password: str):
    status = await update.message.reply_text("🔓 <b>Unlocking PDF...</b>", parse_mode=ParseMode.HTML)
    uid = update.effective_user.id
    stem = Path(doc.file_name or "document.pdf").stem
    in_path = temp_dir / f"unlock_{uid}_{doc.file_id}.pdf"
    out_path = temp_dir / f"{stem}_unlocked.pdf"
    meta = context.user_data.get("last_pdf_meta") or {}
    try:
        await download_tg_file(
            context.bot,
            doc,
            in_path,
            chat_id=meta.get("chat_id", update.effective_chat.id),
            message_id=meta.get("message_id"),
            status_msg=status,
        )
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _unlock_sync, str(in_path), str(out_path), password)
        await upload_tg_file(
            context.bot,
            update.effective_chat.id,
            out_path,
            filename=out_path.name,
            caption="🔓 PDF unlocked!",
            parse_mode=None,
            reply_to_message_id=update.message.message_id,
            status_msg=status,
        )
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        for p in (in_path, out_path):
            if p.exists():
                p.unlink()


async def watermark_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("last_pdf"):
        return await update.message.reply_text("⚠️ Pehle ek PDF send karein, phir /watermark use karein.")
    context.user_data["waiting_for_watermark"] = True
    await update.message.reply_text("✍️ Watermark text bhejein:")


def _watermark_sync(in_path: str, out_path: str, text: str):
    doc = fitz.open(in_path)
    for page in doc:
        r = page.rect
        page.insert_text(
            fitz.Point(r.width * 0.15, r.height * 0.5),
            text,
            fontsize=36,
            color=(0.75, 0.75, 0.75),
            overlay=True,
        )
    doc.save(out_path, deflate=True, garbage=3)
    doc.close()


async def process_pdf_watermark(update: Update, context: ContextTypes.DEFAULT_TYPE, doc, temp_dir: Path, text: str):
    status = await update.message.reply_text("✍️ <b>Adding watermark...</b>", parse_mode=ParseMode.HTML)
    uid = update.effective_user.id
    stem = Path(doc.file_name or "document.pdf").stem
    in_path = temp_dir / f"wm_{uid}_{doc.file_id}.pdf"
    out_path = temp_dir / f"{stem}_watermarked.pdf"
    meta = context.user_data.get("last_pdf_meta") or {}
    try:
        await download_tg_file(
            context.bot,
            doc,
            in_path,
            chat_id=meta.get("chat_id", update.effective_chat.id),
            message_id=meta.get("message_id"),
            status_msg=status,
        )
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _watermark_sync, str(in_path), str(out_path), text)
        await upload_tg_file(
            context.bot,
            update.effective_chat.id,
            out_path,
            filename=out_path.name,
            caption="✍️ Watermark added!",
            parse_mode=None,
            reply_to_message_id=update.message.message_id,
            status_msg=status,
        )
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        for p in (in_path, out_path):
            if p.exists():
                p.unlink()
