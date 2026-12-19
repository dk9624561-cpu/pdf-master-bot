import asyncio
import io
import zipfile
from pathlib import Path
import fitz
from PIL import Image
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

TEMP_DIR = Path(__file__).parent.parent / "temp_files"
TEMP_DIR.mkdir(parents=True, exist_ok=True)


# ---------- OCR ----------
async def ocr_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting_for_ocr"] = True
    await update.message.reply_text("🔍 Text extract karne ke liye ek image bhejein:")


async def process_ocr(update: Update, context: ContextTypes.DEFAULT_TYPE, photo):
    status = await update.message.reply_text("🔍 <b>Scanning image...</b>", parse_mode=ParseMode.HTML)
    path = TEMP_DIR / f"ocr_{update.effective_user.id}_{photo.file_id}.jpg"
    try:
        tg_file = await context.bot.get_file(photo.file_id)
        await tg_file.download_to_drive(custom_path=str(path))
        import pytesseract
        text = await asyncio.get_running_loop().run_in_executor(None, lambda: pytesseract.image_to_string(Image.open(path)).strip())
        await status.edit_text(text[:4000] if text else "⚠️ Image me koi text nahi mila.")
    except Exception as e:
        await status.edit_text(f"❌ <b>OCR failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        if path.exists():
            path.unlink()


# ---------- Link to PDF ----------
async def link2pdf_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting_for_link2pdf"] = True
    await update.message.reply_text("🌐 Koi webpage URL bhejein (e.g. https://example.com):")


async def process_link2pdf(update: Update, context: ContextTypes.DEFAULT_TYPE, url: str):
    status = await update.message.reply_text("🌐 <b>Fetching URL...</b>", parse_mode=ParseMode.HTML)
    out_path = TEMP_DIR / f"link_{update.effective_user.id}.pdf"
    try:
        import httpx
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            r = await client.get(url.strip())
            r.raise_for_status()
        doc = fitz.open()
        page = doc.new_page()
        page.insert_textbox(fitz.Rect(36, 36, 559, 806), r.text[:15000], fontsize=10)
        doc.save(str(out_path))
        doc.close()
        with open(out_path, "rb") as f:
            await update.message.reply_document(document=f, filename="webpage.pdf", caption=f"✅ PDF from {url}")
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        if out_path.exists():
            out_path.unlink()


# ---------- Office Convert ----------
async def office_convert_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📝 PDF → Word (.docx)", callback_data="office:pdf2word"),
            InlineKeyboardButton("📄 Word → PDF", callback_data="office:word2pdf"),
        ]
    ])
    await update.message.reply_text("📄 <b>Office Converter</b>\nMode chunein:", reply_markup=kb, parse_mode=ParseMode.HTML)


async def office_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    mode = query.data.split(":", 1)[1]
    context.user_data["office_mode"] = mode
    label = "PDF" if mode == "pdf2word" else ".docx"
    await query.edit_message_text(f"✅ Mode: <b>{mode}</b>. Ab {label} file bhejein.", parse_mode=ParseMode.HTML)


async def process_office_doc(update: Update, context: ContextTypes.DEFAULT_TYPE, doc):
    mode = context.user_data.pop("office_mode", None)
    status = await update.message.reply_text("📄 <b>Converting...</b>", parse_mode=ParseMode.HTML)
    uid = update.effective_user.id
    stem = Path(doc.file_name or "file").stem
    in_path = TEMP_DIR / f"off_{uid}_{doc.file_id}_{doc.file_name or 'doc'}"
    out_path = TEMP_DIR / f"{stem}.{'docx' if mode == 'pdf2word' else 'pdf'}"
    try:
        tg_file = await context.bot.get_file(doc.file_id)
        await tg_file.download_to_drive(custom_path=str(in_path))
        if mode == "pdf2word":
            from docx import Document
            d = Document()
            pdf = fitz.open(str(in_path))
            for i, page in enumerate(pdf, 1):
                d.add_heading(f"Page {i}", level=2)
                d.add_paragraph(page.get_text("text"))
            pdf.close()
            d.save(str(out_path))
        else:
            from docx import Document
            d = Document(str(in_path))
            text = "\n".join(p.text for p in d.paragraphs)
            pdf = fitz.open()
            page = pdf.new_page()
            page.insert_textbox(fitz.Rect(36, 36, 559, 806), text or "(Empty document)", fontsize=11)
            pdf.save(str(out_path))
            pdf.close()
        with open(out_path, "rb") as f:
            await update.message.reply_document(document=f, filename=out_path.name, caption="✅ Converted!")
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        for p in (in_path, out_path):
            if p.exists():
                p.unlink()


# ---------- Compress Image ----------
async def compress_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting_for_compress"] = True
    await update.message.reply_text("🗜️ Compress karne ke liye ek image bhejein:")


async def process_compress(update: Update, context: ContextTypes.DEFAULT_TYPE, photo):
    in_path = TEMP_DIR / f"cmp_{update.effective_user.id}_{photo.file_id}.jpg"
    out_path = TEMP_DIR / f"cmp_{update.effective_user.id}_{photo.file_id}_min.jpg"
    try:
        tg_file = await context.bot.get_file(photo.file_id)
        await tg_file.download_to_drive(custom_path=str(in_path))
        img = Image.open(in_path).convert("RGB")
        img.save(out_path, "JPEG", optimize=True, quality=50)
        with open(out_path, "rb") as f:
            await update.message.reply_document(
                document=f,
                filename="compressed.jpg",
                caption=f"🗜️ {in_path.stat().st_size // 1024} KB → {out_path.stat().st_size // 1024} KB",
            )
    finally:
        for p in (in_path, out_path):
            if p.exists():
                p.unlink()


# ---------- Image Format Converter ----------
async def img_convert_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("PNG", callback_data="convert_to:PNG"),
            InlineKeyboardButton("JPEG", callback_data="convert_to:JPEG"),
            InlineKeyboardButton("WEBP", callback_data="convert_to:WEBP"),
        ]
    ])
    await update.message.reply_text("🖼️ Target format chunein:", reply_markup=kb)


async def format_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    fmt = query.data.split(":", 1)[1]
    context.user_data["img_convert_fmt"] = fmt
    context.user_data["waiting_for_img_convert"] = True
    await query.edit_message_text(f"✅ Format: <b>{fmt}</b>. Ab photo bhejein.", parse_mode=ParseMode.HTML)


async def process_img_convert(update: Update, context: ContextTypes.DEFAULT_TYPE, photo):
    fmt = context.user_data.pop("img_convert_fmt", "PNG")
    ext = "jpg" if fmt == "JPEG" else fmt.lower()
    in_path = TEMP_DIR / f"ic_{update.effective_user.id}_{photo.file_id}.jpg"
    out_path = TEMP_DIR / f"converted_{update.effective_user.id}.{ext}"
    try:
        tg_file = await context.bot.get_file(photo.file_id)
        await tg_file.download_to_drive(custom_path=str(in_path))
        img = Image.open(in_path)
        if fmt == "JPEG":
            img = img.convert("RGB")
        img.save(out_path, fmt)
        with open(out_path, "rb") as f:
            await update.message.reply_document(document=f, filename=out_path.name, caption=f"✅ Converted to {fmt}!")
    finally:
        for p in (in_path, out_path):
            if p.exists():
                p.unlink()


# ---------- Image Lock (Password-protected PDF) ----------
async def img_lock_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting_for_img_lock"] = True
    await update.message.reply_text("🔒 Lock karne ke liye image bhejein:")


async def process_img_lock(update: Update, context: ContextTypes.DEFAULT_TYPE, photo):
    path = TEMP_DIR / f"imglock_{update.effective_user.id}_{photo.file_id}.jpg"
    tg_file = await context.bot.get_file(photo.file_id)
    await tg_file.download_to_drive(custom_path=str(path))
    context.user_data["img_lock_path"] = str(path)
    context.user_data["waiting_for_img_lock_pwd"] = True
    await update.message.reply_text("🔑 Password bhejein (image encrypted PDF me save hogi):")


async def process_img_lock_pwd(update: Update, context: ContextTypes.DEFAULT_TYPE, password: str):
    in_path = context.user_data.pop("img_lock_path", None)
    if not in_path or not Path(in_path).exists():
        return await update.message.reply_text("⚠️ Pehle /imglock se image bhejein.")
    out_path = TEMP_DIR / f"locked_image_{update.effective_user.id}.pdf"
    try:
        img_doc = fitz.open(in_path)
        pdf_bytes = img_doc.convert_to_pdf()
        img_doc.close()
        pdf = fitz.open("pdf", pdf_bytes)
        pdf.save(str(out_path), encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw=password, user_pw=password)
        pdf.close()
        with open(out_path, "rb") as f:
            await update.message.reply_document(document=f, filename="locked_image.pdf", caption="🔒 Image locked in PDF!")
    finally:
        for p in (Path(in_path), out_path):
            if p.exists():
                p.unlink()


# ---------- Extract Images from PDF ----------
async def extract_images_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting_for_extract_img"] = True
    await update.message.reply_text("📂 Embedded images nikalne ke liye PDF bhejein:")


async def process_extract_images(update: Update, context: ContextTypes.DEFAULT_TYPE, doc):
    status = await update.message.reply_text("📂 <b>Extracting images...</b>", parse_mode=ParseMode.HTML)
    in_path = TEMP_DIR / f"ext_{update.effective_user.id}_{doc.file_id}.pdf"
    zip_path = TEMP_DIR / f"ext_{update.effective_user.id}_{doc.file_id}.zip"
    try:
        tg_file = await context.bot.get_file(doc.file_id)
        await tg_file.download_to_drive(custom_path=str(in_path))
        pdf = fitz.open(str(in_path))
        count = 0
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for p_idx, page in enumerate(pdf, 1):
                for img_idx, img in enumerate(page.get_images(full=True), 1):
                    base = pdf.extract_image(img[0])
                    zf.writestr(f"p{p_idx}_img{img_idx}.{base.get('ext', 'png')}", base["image"])
                    count += 1
        pdf.close()
        if count == 0:
            return await status.edit_text("ℹ️ Is PDF me koi embedded image nahi mili.")
        with open(zip_path, "rb") as f:
            await update.message.reply_document(document=f, filename="extracted_images.zip", caption=f"✅ {count} images extracted!")
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        for p in (in_path, zip_path):
            if p.exists():
                p.unlink()


# ---------- Remove Page ----------
async def remove_page_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting_for_remove_page"] = True
    await update.message.reply_text("🗑️ Page delete karne ke liye PDF bhejein:")


async def process_remove_page_pdf(update: Update, context: ContextTypes.DEFAULT_TYPE, doc):
    path = TEMP_DIR / f"rm_{update.effective_user.id}_{doc.file_id}.pdf"
    tg_file = await context.bot.get_file(doc.file_id)
    await tg_file.download_to_drive(custom_path=str(path))
    context.user_data["remove_page_path"] = str(path)
    context.user_data["remove_page_name"] = doc.file_name or "document.pdf"
    context.user_data["waiting_for_remove_page_num"] = True
    await update.message.reply_text("Kaunse page number delete karna hai? (e.g. `2` ya `2,4`):")


async def process_remove_page_num(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str):
    in_path = context.user_data.pop("remove_page_path", None)
    name = context.user_data.pop("remove_page_name", "document.pdf")
    if not in_path or not Path(in_path).exists():
        return await update.message.reply_text("⚠️ Pehle /removepage se PDF bhejein.")
    out_path = TEMP_DIR / f"{Path(name).stem}_edited.pdf"
    try:
        nums = sorted({int(x.strip()) - 1 for x in text.split(",") if x.strip().isdigit()}, reverse=True)
        pdf = fitz.open(in_path)
        for n in nums:
            if 0 <= n < len(pdf):
                pdf.delete_page(n)
        pdf.save(str(out_path), deflate=True, garbage=3)
        pdf.close()
        with open(out_path, "rb") as f:
            await update.message.reply_document(document=f, filename=out_path.name, caption="✅ Pages removed!")
    except Exception as e:
        await update.message.reply_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        for p in (Path(in_path), out_path):
            if p.exists():
                p.unlink()


# ---------- Text to PDF ----------
async def text2pdf_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting_for_text2pdf"] = True
    await update.message.reply_text("📝 Wo text bhejein jise PDF me badalna hai:")


async def process_text2pdf(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str):
    out_path = TEMP_DIR / f"text_{update.effective_user.id}.pdf"
    try:
        pdf = fitz.open()
        page = pdf.new_page()
        page.insert_textbox(fitz.Rect(36, 36, 559, 806), text, fontsize=11)
        pdf.save(str(out_path))
        pdf.close()
        with open(out_path, "rb") as f:
            await update.message.reply_document(document=f, filename="notes.pdf", caption="✅ Text converted to PDF!")
    finally:
        if out_path.exists():
            out_path.unlink()
