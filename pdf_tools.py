import asyncio
from pathlib import Path
import fitz
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from hariom.tg_files import download_tg_file, upload_tg_file

TEMP_DIR = Path(__file__).parent / "temp_files"
TEMP_DIR.mkdir(parents=True, exist_ok=True)


async def merge_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["merge_mode"] = True
    context.user_data["merge_files"] = []
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔗 Merge Now", callback_data="do_merge"),
            InlineKeyboardButton("❌ Cancel", callback_data="cancel_merge"),
        ]
    ])
    await update.message.reply_text(
        "🔗 <b>PDF Merge Mode</b>\n<blockquote>Ek-ek karke PDFs bhejein (20MB/50MB+ up to 2GB supported). Jab sab bhej dein to <b>Merge Now</b> dabayein.</blockquote>",
        reply_markup=kb,
        parse_mode=ParseMode.HTML,
    )


async def handle_merge_docs(update: Update, context: ContextTypes.DEFAULT_TYPE, doc):
    files = context.user_data.setdefault("merge_files", [])
    path = TEMP_DIR / f"merge_{update.effective_user.id}_{len(files)}_{doc.file_id}.pdf"
    status = await update.message.reply_text(f"📥 <b>Adding {doc.file_name}...</b>", parse_mode=ParseMode.HTML)
    try:
        await download_tg_file(
            context.bot,
            doc,
            path,
            chat_id=update.effective_chat.id,
            message_id=update.message.message_id,
            status_msg=status,
        )
        files.append(str(path))
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(f"🔗 Merge Now ({len(files)})", callback_data="do_merge"),
                InlineKeyboardButton("❌ Cancel", callback_data="cancel_merge"),
            ]
        ])
        await status.edit_text(
            f"✅ Added <b>{doc.file_name}</b> ({len(files)} total). Aur bhejein ya Merge dabayein.",
            reply_markup=kb,
            parse_mode=ParseMode.HTML,
        )
    except Exception as e:
        path.unlink(missing_ok=True)
        await status.edit_text(f"❌ <b>Download failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)


def _merge_sync(paths: list, out_path: str) -> int:
    merged = fitz.open()
    for p in paths:
        src = fitz.open(p)
        merged.insert_pdf(src)
        src.close()
    total = len(merged)
    merged.save(out_path, deflate=True, garbage=3)
    merged.close()
    return total


async def merge_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    files = context.user_data.pop("merge_files", [])
    context.user_data["merge_mode"] = False

    if query.data == "cancel_merge":
        for p in files:
            if Path(p).exists():
                Path(p).unlink()
        return await query.edit_message_text("❌ Merge cancelled.")

    if len(files) < 2:
        for p in files:
            if Path(p).exists():
                Path(p).unlink()
        return await query.edit_message_text("⚠️ Merge ke liye kam se kam 2 PDF bhejein.")

    out_path = TEMP_DIR / f"merged_{query.from_user.id}.pdf"
    await query.edit_message_text("🔗 <b>Merging PDFs...</b>", parse_mode=ParseMode.HTML)
    try:
        loop = asyncio.get_running_loop()
        total = await loop.run_in_executor(None, _merge_sync, files, str(out_path))
        await upload_tg_file(
            context.bot,
            query.message.chat_id,
            out_path,
            filename="merged.pdf",
            caption=f"✅ <b>Merged!</b> Total pages: {total}",
            parse_mode=ParseMode.HTML,
            status_msg=query.message,
        )
        await query.message.delete()
    except Exception as e:
        await query.edit_message_text(f"❌ <b>Merge failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        for p in files:
            if Path(p).exists():
                Path(p).unlink()
        if out_path.exists():
            out_path.unlink()


async def split_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["split_mode"] = True
    await update.message.reply_text(
        "✂️ <b>PDF Split Mode</b>\n<blockquote>Ek PDF bhejein, main use do equal parts me split kar dunga.</blockquote>",
        parse_mode=ParseMode.HTML,
    )


def _split_sync(in_path: str, out1: str, out2: str):
    doc = fitz.open(in_path)
    total = len(doc)
    if total < 2:
        doc.close()
        return total, 0, 0
    mid = total // 2
    p1 = fitz.open()
    p1.insert_pdf(doc, from_page=0, to_page=mid - 1)
    p1.save(out1, deflate=True, garbage=3)
    p1.close()
    p2 = fitz.open()
    p2.insert_pdf(doc, from_page=mid, to_page=total - 1)
    p2.save(out2, deflate=True, garbage=3)
    p2.close()
    doc.close()
    return total, mid, total - mid


async def process_pdf_split(update: Update, context: ContextTypes.DEFAULT_TYPE, doc, temp_dir: Path):
    status = await update.message.reply_text("📥 <b>Downloading PDF...</b>", parse_mode=ParseMode.HTML)
    uid = update.effective_user.id
    stem = Path(doc.file_name or "document.pdf").stem
    in_path = temp_dir / f"split_{uid}_{doc.file_id}.pdf"
    out1 = temp_dir / f"{stem}_part1.pdf"
    out2 = temp_dir / f"{stem}_part2.pdf"
    try:
        await download_tg_file(
            context.bot,
            doc,
            in_path,
            chat_id=update.effective_chat.id,
            message_id=update.message.message_id,
            status_msg=status,
        )
        await status.edit_text("✂️ <b>Splitting PDF...</b>", parse_mode=ParseMode.HTML)
        loop = asyncio.get_running_loop()
        total, c1, c2 = await loop.run_in_executor(None, _split_sync, str(in_path), str(out1), str(out2))
        if total < 2:
            return await status.edit_text("⚠️ PDF me sirf 1 page hai, split nahi ho sakti.")
        await upload_tg_file(
            context.bot,
            update.effective_chat.id,
            out1,
            filename=out1.name,
            caption=f"📄 Part 1 ({c1} pages)",
            parse_mode=None,
            reply_to_message_id=update.message.message_id,
            status_msg=status,
            progress_label="📤 <b>Uploading Part 1/2...</b>",
        )
        await upload_tg_file(
            context.bot,
            update.effective_chat.id,
            out2,
            filename=out2.name,
            caption=f"📄 Part 2 ({c2} pages)",
            parse_mode=None,
            reply_to_message_id=update.message.message_id,
            status_msg=status,
            progress_label="📤 <b>Uploading Part 2/2...</b>",
        )
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ <b>Split failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        for p in (in_path, out1, out2):
            if p.exists():
                p.unlink()


async def topdf_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["topdf_mode"] = True
    context.user_data["topdf_files"] = []
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📄 Create PDF", callback_data="do_topdf"),
            InlineKeyboardButton("❌ Cancel", callback_data="cancel_topdf"),
        ]
    ])
    await update.message.reply_text(
        "📄 <b>Photos to PDF</b>\n<blockquote>Photos bhejein. Sab bhejne ke baad <b>Create PDF</b> dabayein.</blockquote>",
        reply_markup=kb,
        parse_mode=ParseMode.HTML,
    )


async def handle_topdf_photos(update: Update, context: ContextTypes.DEFAULT_TYPE, photo):
    files = context.user_data.setdefault("topdf_files", [])
    path = TEMP_DIR / f"topdf_{update.effective_user.id}_{len(files)}_{photo.file_id}.jpg"
    status = await update.message.reply_text("📥 <b>Downloading photo...</b>", parse_mode=ParseMode.HTML)
    await download_tg_file(
        context.bot,
        photo,
        path,
        chat_id=update.effective_chat.id,
        message_id=update.message.message_id,
        status_msg=status,
    )
    files.append(str(path))
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(f"📄 Create PDF ({len(files)})", callback_data="do_topdf"),
            InlineKeyboardButton("❌ Cancel", callback_data="cancel_topdf"),
        ]
    ])
    await status.edit_text(f"✅ Photo #{len(files)} added.", reply_markup=kb)


def _images_to_pdf_sync(paths: list, out_path: str):
    pdf = fitz.open()
    for p in paths:
        img_doc = fitz.open(p)
        pdf_bytes = img_doc.convert_to_pdf()
        img_doc.close()
        page_doc = fitz.open("pdf", pdf_bytes)
        pdf.insert_pdf(page_doc)
        page_doc.close()
    pdf.save(out_path, deflate=True, garbage=3)
    pdf.close()


async def topdf_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    files = context.user_data.pop("topdf_files", [])
    context.user_data["topdf_mode"] = False

    if query.data == "cancel_topdf":
        for p in files:
            if Path(p).exists():
                Path(p).unlink()
        return await query.edit_message_text("❌ Cancelled.")

    if not files:
        return await query.edit_message_text("⚠️ Pehle kam se kam 1 photo bhejein.")

    out_path = TEMP_DIR / f"photos_{query.from_user.id}.pdf"
    await query.edit_message_text("📄 <b>Creating PDF...</b>", parse_mode=ParseMode.HTML)
    try:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _images_to_pdf_sync, files, str(out_path))
        await upload_tg_file(
            context.bot,
            query.message.chat_id,
            out_path,
            filename="photos.pdf",
            caption=f"✅ <b>PDF Ready!</b> ({len(files)} pages)",
            parse_mode=ParseMode.HTML,
            status_msg=query.message,
        )
        await query.message.delete()
    except Exception as e:
        await query.edit_message_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        for p in files:
            if Path(p).exists():
                Path(p).unlink()
        if out_path.exists():
            out_path.unlink()
