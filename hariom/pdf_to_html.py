import asyncio
import html
from pathlib import Path
import fitz
from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from hariom.tg_files import download_tg_file, upload_tg_file


async def html_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🌐 <b>PDF to HTML</b>\n<blockquote>Ek PDF bhejein, main use webpage (.html) me convert kar dunga.</blockquote>",
        parse_mode=ParseMode.HTML,
    )


def _pdf_to_html_sync(in_path: str, out_path: str, title: str):
    doc = fitz.open(in_path)
    parts = [
        f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{html.escape(title)}</title>"
        "<style>body{font-family:Arial,sans-serif;max-width:900px;margin:20px auto;padding:0 16px;}"
        ".page{border:1px solid #ddd;padding:16px;margin-bottom:20px;border-radius:8px;}</style></head><body>"
    ]
    for i, page in enumerate(doc, 1):
        parts.append(f"<div class='page'><h3>Page {i}</h3>{page.get_text('html')}</div>")
    parts.append("</body></html>")
    doc.close()
    Path(out_path).write_text("\n".join(parts), encoding="utf-8")


async def process_pdf_to_html(update: Update, context: ContextTypes.DEFAULT_TYPE, doc, temp_dir: Path, user_id: int):
    status = await update.message.reply_text("📥 <b>Downloading PDF...</b>", parse_mode=ParseMode.HTML)
    stem = Path(doc.file_name or "document.pdf").stem
    in_path = temp_dir / f"{user_id}_{doc.file_id}.pdf"
    out_path = temp_dir / f"{user_id}_{doc.file_id}.html"
    try:
        await download_tg_file(
            context.bot,
            doc,
            in_path,
            chat_id=update.effective_chat.id,
            message_id=update.message.message_id,
            status_msg=status,
        )
        await status.edit_text("🌐 <b>Converting PDF to HTML...</b>", parse_mode=ParseMode.HTML)
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _pdf_to_html_sync, str(in_path), str(out_path), stem)
        await upload_tg_file(
            context.bot,
            update.effective_chat.id,
            out_path,
            filename=f"{stem}.html",
            caption="✅ HTML file ready!",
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
