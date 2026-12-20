import asyncio
import zipfile
from pathlib import Path
import fitz
from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from hariom.tg_files import download_tg_file, upload_tg_file


async def img_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🖼️ <b>PDF to Images</b>\n<blockquote>Kripya ek PDF bhejein, main sabhi pages ko HD PNG images (ZIP) me convert kar dunga.</blockquote>",
        parse_mode=ParseMode.HTML,
    )


def _pdf_to_zip_sync(pdf_path: str, zip_path: str) -> int:
    doc = fitz.open(pdf_path)
    count = len(doc)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for i, page in enumerate(doc, 1):
            pix = page.get_pixmap(dpi=150)
            zf.writestr(f"page_{i:03d}.png", pix.tobytes("png"))
    doc.close()
    return count


async def process_pdf_to_zip(update: Update, context: ContextTypes.DEFAULT_TYPE, doc, temp_dir: Path, user_id: int):
    status = await update.message.reply_text("📥 <b>Downloading PDF...</b>", parse_mode=ParseMode.HTML)
    in_path = temp_dir / f"{user_id}_{doc.file_id}_img.pdf"
    zip_name = f"{Path(doc.file_name or 'document.pdf').stem}_images.zip"
    zip_path = temp_dir / f"{user_id}_{doc.file_id}_images.zip"
    try:
        await download_tg_file(
            context.bot,
            doc,
            in_path,
            chat_id=update.effective_chat.id,
            message_id=update.message.message_id,
            status_msg=status,
        )
        await status.edit_text("🖼️ <b>Converting pages to images...</b>", parse_mode=ParseMode.HTML)
        loop = asyncio.get_running_loop()
        pages = await loop.run_in_executor(None, _pdf_to_zip_sync, str(in_path), str(zip_path))
        await upload_tg_file(
            context.bot,
            update.effective_chat.id,
            zip_path,
            filename=zip_name,
            caption=f"✅ <b>Done!</b> {pages} pages extracted as PNG ZIP.",
            parse_mode=ParseMode.HTML,
            reply_to_message_id=update.message.message_id,
            status_msg=status,
        )
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        for p in (in_path, zip_path):
            if p.exists():
                p.unlink()
