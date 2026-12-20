import asyncio
import html
import logging
import os
from pathlib import Path
from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from converter import convert_html_to_pdf, get_browser_path
from hariom.tg_files import download_tg_file, upload_tg_file

logger = logging.getLogger("HtmlToPdf")
TEMP_DIR = Path(__file__).parent.parent / "temp_files"
TEMP_DIR.mkdir(parents=True, exist_ok=True)


async def html2pdf_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting_for_html2pdf"] = True
    welcome_text = (
        "👋 <b>Lecture Summary HTML to PDF</b>\n\n"
        "<blockquote>📌 <b>Kaise use karein?</b>\n"
        "1. Mujhe koi bhi Lecture Summary <code>.html</code> ya <code>.htm</code> file bhejiye (seedha bhi bhej sakte hain!).\n"
        "2. Main turant usko ek ultra-clean, stylish <b>1 ya 2 page ke A4 PDF</b> me convert karke bhej dunga.\n\n"
        "✨ <b>Features:</b>\n"
        "• Modern 2-Column Compact Layout\n"
        "• Crisp Hindi Devanagari typography\n"
        "• Topic badges aur timestamps highlight\n"
        "• Exactly 1-2 pages me print-ready fit</blockquote>\n\n"
        "Bas abhi koi bhi <code>.html</code> file send kijiye! 🚀"
    )
    await update.message.reply_text(welcome_text, parse_mode=ParseMode.HTML)


async def process_html_file_to_pdf(update: Update, context: ContextTypes.DEFAULT_TYPE, doc):
    file_name = doc.file_name or "summary.html"
    mime = (getattr(doc, "mime_type", "") or "").lower()
    if not (file_name.lower().endswith((".html", ".htm")) or mime == "text/html"):
        return await update.message.reply_text(
            "⚠️ Kripya valid <code>.html</code> ya <code>.htm</code> file bhejiye jo lecture summary ho.",
            parse_mode=ParseMode.HTML,
        )

    status_msg = await update.message.reply_text(
        "📥 <b>File prapt hui!</b> HTML process ho rahi hai aur 2-column PDF banayi ja rahi hai... ⏳",
        parse_mode=ParseMode.HTML,
    )

    base_clean_name = os.path.splitext(os.path.basename(file_name))[0] or "Summary"
    # Space-free ASCII temp paths so headless Chromium on Linux/Railway never fails on filenames
    safe_stem = f"html2pdf_{update.effective_chat.id}_{update.message.message_id}"
    input_file_path = TEMP_DIR / f"{safe_stem}.html"
    output_pdf_path = TEMP_DIR / f"{safe_stem}.pdf"

    try:
        await download_tg_file(
            context.bot,
            doc,
            input_file_path,
            chat_id=update.effective_chat.id,
            message_id=update.message.message_id,
            status_msg=status_msg,
            progress_label="📥 <b>Downloading HTML...</b>",
        )

        try:
            await status_msg.edit_text(
                "⚙️ <b>Converting HTML to 2-Column PDF...</b>",
                parse_mode=ParseMode.HTML,
            )
        except Exception:
            pass

        browser = get_browser_path()
        logger.info("html2pdf start: browser=%s exists=%s input=%s", browser, os.path.exists(browser), input_file_path)

        loop = asyncio.get_running_loop()
        success, pages, title = await loop.run_in_executor(
            None, convert_html_to_pdf, str(input_file_path), str(output_pdf_path)
        )

        if not success or not output_pdf_path.exists():
            logger.error("html2pdf failed: browser=%s success=%s output_exists=%s", browser, success, output_pdf_path.exists())
            return await status_msg.edit_text(
                "❌ PDF convert karne me samasya aayi. "
                f"(Browser: <code>{html.escape(str(browser))}</code>) "
                "Kripya check karein ki HTML file sahi hai aur server par Chromium installed hai.",
                parse_mode=ParseMode.HTML,
            )

        safe_title = html.escape(title or base_clean_name)
        caption = (
            f"✅ <b>{safe_title}</b>\n"
            f"📄 <b>Total Pages:</b> {pages} Page(s)\n"
            f"⚡ Clean 2-Column High-Yield Print Layout"
        )

        await upload_tg_file(
            context.bot,
            update.effective_chat.id,
            output_pdf_path,
            filename=f"{base_clean_name}_Summary.pdf",
            caption=caption,
            parse_mode=ParseMode.HTML,
            reply_to_message_id=update.message.message_id,
            status_msg=status_msg,
            progress_label="📤 <b>Uploading Summary PDF...</b>",
        )
        await status_msg.delete()

    except Exception as e:
        logger.error("html2pdf error: %s", e, exc_info=True)
        try:
            await status_msg.edit_text(f"❌ Error: <code>{html.escape(str(e)[:250])}</code>", parse_mode=ParseMode.HTML)
        except Exception:
            pass
    finally:
        input_file_path.unlink(missing_ok=True)
        output_pdf_path.unlink(missing_ok=True)
