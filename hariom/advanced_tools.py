import asyncio
import io
import re
import zipfile
from pathlib import Path
import fitz
from PIL import Image
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from hariom.tg_files import (
    MAX_FILE_SIZE_BYTES,
    MAX_FILE_SIZE_MB,
    download_tg_file,
    format_size,
    upload_tg_file,
)

TEMP_DIR = Path(__file__).parent.parent / "temp_files"
TEMP_DIR.mkdir(parents=True, exist_ok=True)

_SIZE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(kb|mb|k|m|gb|g)\s*$", re.I)

_COMPRESS_PRESETS = [
    ("100 KB", 100 * 1024),
    ("200 KB", 200 * 1024),
    ("500 KB", 500 * 1024),
    ("1 MB", 1 * 1024 * 1024),
    ("2 MB", 2 * 1024 * 1024),
    ("5 MB", 5 * 1024 * 1024),
    ("10 MB", 10 * 1024 * 1024),
    ("20 MB", 20 * 1024 * 1024),
    ("50 MB", 50 * 1024 * 1024),
]

_COMPRESS_FLAGS = (
    "waiting_for_compress",
    "waiting_for_compress_size",
)


def parse_size_limit(text: str):
    """Parse user size strings like '500 KB', '1.5mb', '20 MB', '1 GB' into bytes."""
    if not text:
        return None
    m = _SIZE_RE.match(text.strip())
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2).lower()
    if unit in ("k", "kb"):
        size_bytes = int(val * 1024)
    elif unit in ("m", "mb"):
        size_bytes = int(val * 1024 * 1024)
    else:
        size_bytes = int(val * 1024 * 1024 * 1024)
    if size_bytes < 10 * 1024 or size_bytes > MAX_FILE_SIZE_BYTES:
        return None
    return size_bytes


def _compress_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("100 KB", callback_data="cmp_set:100KB"),
            InlineKeyboardButton("200 KB", callback_data="cmp_set:200KB"),
            InlineKeyboardButton("500 KB", callback_data="cmp_set:500KB"),
        ],
        [
            InlineKeyboardButton("1 MB", callback_data="cmp_set:1MB"),
            InlineKeyboardButton("2 MB", callback_data="cmp_set:2MB"),
            InlineKeyboardButton("5 MB", callback_data="cmp_set:5MB"),
        ],
        [
            InlineKeyboardButton("10 MB", callback_data="cmp_set:10MB"),
            InlineKeyboardButton("20 MB", callback_data="cmp_set:20MB"),
            InlineKeyboardButton("50 MB", callback_data="cmp_set:50MB"),
        ],
        [
            InlineKeyboardButton("✏️ Custom Size (KB/MB)", callback_data="cmp_custom"),
            InlineKeyboardButton("⚡ Auto", callback_data="cmp_set:auto"),
        ],
        [InlineKeyboardButton("❌ Cancel", callback_data="cmp_cancel")],
    ])


def _ready_compress_kb(has_last_pdf: bool) -> InlineKeyboardMarkup:
    rows = []
    if has_last_pdf:
        rows.append([InlineKeyboardButton("📄 Last PDF Compress Karein", callback_data="cmp_last_pdf")])
    rows.append([
        InlineKeyboardButton("📏 Size Badlein", callback_data="cmp_menu"),
        InlineKeyboardButton("❌ Cancel", callback_data="cmp_cancel"),
    ])
    return InlineKeyboardMarkup(rows)


def _label_for_target(target_bytes) -> str:
    return f"≤ {format_size(target_bytes)}" if target_bytes else "Auto (Balanced)"


def _recompress_embedded_images(src_path: str, dst_path: str, max_dim: int, quality: int):
    doc = fitz.open(src_path)
    processed_xrefs = set()
    for page in doc:
        for img_info in page.get_images(full=True):
            xref = img_info[0]
            if xref in processed_xrefs:
                continue
            processed_xrefs.add(xref)
            try:
                base = doc.extract_image(xref)
                raw = base.get("image")
                if not raw:
                    continue
                with Image.open(io.BytesIO(raw)) as pil_img:
                    if pil_img.mode in ("RGBA", "LA", "P"):
                        bg = Image.new("RGB", pil_img.size, (255, 255, 255))
                        if pil_img.mode == "P":
                            pil_img = pil_img.convert("RGBA")
                        bg.paste(pil_img, mask=pil_img.split()[-1] if pil_img.mode in ("RGBA", "LA") else None)
                        pil_img = bg
                    elif pil_img.mode != "RGB":
                        pil_img = pil_img.convert("RGB")
                    w, h = pil_img.size
                    if max(w, h) > max_dim:
                        scale = max_dim / float(max(w, h))
                        pil_img = pil_img.resize(
                            (max(1, int(w * scale)), max(1, int(h * scale))),
                            Image.Resampling.LANCZOS,
                        )
                    buf = io.BytesIO()
                    pil_img.save(buf, format="JPEG", quality=quality, optimize=True)
                    new_bytes = buf.getvalue()
                    if len(new_bytes) < len(raw):
                        page.replace_image(xref, stream=new_bytes)
            except Exception:
                continue
    doc.save(
        dst_path,
        garbage=4,
        deflate=True,
        deflate_images=True,
        deflate_fonts=True,
        clean=True,
    )
    doc.close()


def _rasterize_pdf(src_path: str, dst_path: str, dpi: int, quality: int, grayscale: bool = False):
    src = fitz.open(src_path)
    out = fitz.open()
    colorspace = fitz.csGRAY if grayscale else fitz.csRGB
    for page in src:
        pix = page.get_pixmap(dpi=dpi, colorspace=colorspace, alpha=False)
        mode = "L" if grayscale else "RGB"
        with Image.frombytes(mode, (pix.width, pix.height), pix.samples) as pil_img:
            buf = io.BytesIO()
            pil_img.save(buf, format="JPEG", quality=quality, optimize=True)
            img_bytes = buf.getvalue()
        new_page = out.new_page(width=page.rect.width, height=page.rect.height)
        new_page.insert_image(new_page.rect, stream=img_bytes)
    src.close()
    out.save(dst_path, garbage=4, deflate=True, clean=True)
    out.close()


def _replace_if_smaller(candidate_path: Path, best_path: Path, best_size: int) -> int:
    cand_size = candidate_path.stat().st_size
    if cand_size < best_size:
        candidate_path.replace(best_path)
        return cand_size
    candidate_path.unlink(missing_ok=True)
    return best_size


def _compress_pdf_to_target_sync(in_path: str, out_path: str, target_bytes: int = None) -> dict:
    src = Path(in_path)
    out = Path(out_path)
    tmp = out.with_suffix(".tmp.pdf")
    orig_size = src.stat().st_size

    check = fitz.open(str(src))
    if check.is_encrypted and not check.authenticate(""):
        check.close()
        raise ValueError("PDF password-protected hai. Pehle /unlock karein.")
    check.close()

    # Step 1: Lossless optimization (always safe and preserves text/vectors)
    doc = fitz.open(str(src))
    doc.save(
        str(out),
        garbage=4,
        deflate=True,
        deflate_images=True,
        deflate_fonts=True,
        clean=True,
    )
    doc.close()
    best_size = out.stat().st_size

    if target_bytes is None:
        # Balanced auto mode: try one gentle embedded image compression pass
        try:
            _recompress_embedded_images(str(src), str(tmp), max_dim=1600, quality=65)
            best_size = _replace_if_smaller(tmp, out, best_size)
        finally:
            tmp.unlink(missing_ok=True)
        return {
            "orig_size": orig_size,
            "final_size": best_size,
            "target_met": True,
            "mode": "auto",
        }

    if best_size <= target_bytes:
        return {
            "orig_size": orig_size,
            "final_size": best_size,
            "target_met": True,
            "mode": "lossless",
        }

    # Step 2: Progressive embedded-image compression (keeps text sharp)
    ratio = target_bytes / max(orig_size, 1)
    img_profiles = [
        (1800, 80),
        (1600, 70),
        (1400, 60),
        (1200, 50),
        (1000, 42),
        (850, 35),
        (700, 28),
        (550, 22),
        (450, 18),
    ]
    if ratio < 0.15:
        img_profiles = img_profiles[4:]
    elif ratio < 0.35:
        img_profiles = img_profiles[2:]
    elif ratio < 0.60:
        img_profiles = img_profiles[1:]

    mode_used = "images"
    try:
        for max_dim, quality in img_profiles:
            _recompress_embedded_images(str(src), str(tmp), max_dim=max_dim, quality=quality)
            best_size = _replace_if_smaller(tmp, out, best_size)
            if best_size <= target_bytes:
                return {
                    "orig_size": orig_size,
                    "final_size": best_size,
                    "target_met": True,
                    "mode": f"images ({max_dim}px, q{quality})",
                }

        # Step 3: Rasterization fallback for heavy vector/scanned PDFs
        raster_profiles = [
            (120, 60, False),
            (100, 50, False),
            (85, 42, False),
            (72, 35, False),
            (60, 28, False),
            (50, 22, False),
            (40, 18, False),
            (60, 25, True),
            (45, 18, True),
            (36, 12, True),
        ]
        if ratio < 0.05:
            raster_profiles = raster_profiles[3:]
        elif ratio < 0.12:
            raster_profiles = raster_profiles[2:]

        for dpi, quality, gray in raster_profiles:
            _rasterize_pdf(str(src), str(tmp), dpi=dpi, quality=quality, grayscale=gray)
            cand_size = tmp.stat().st_size
            if cand_size < best_size:
                tmp.replace(out)
                best_size = cand_size
                mode_used = f"raster ({dpi}dpi, q{quality}{' gray' if gray else ''})"
            else:
                tmp.unlink(missing_ok=True)
            if best_size <= target_bytes:
                return {
                    "orig_size": orig_size,
                    "final_size": best_size,
                    "target_met": True,
                    "mode": mode_used,
                }
    finally:
        tmp.unlink(missing_ok=True)

    return {
        "orig_size": orig_size,
        "final_size": best_size,
        "target_met": best_size <= target_bytes,
        "mode": mode_used,
    }


def _compress_image_to_target_sync(in_path: str, out_path: str, target_bytes: int = None) -> dict:
    src = Path(in_path)
    out = Path(out_path)
    orig_size = src.stat().st_size

    with Image.open(src) as img:
        if img.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            if img.mode == "P":
                img = img.convert("RGBA")
            bg.paste(img, mask=img.split()[-1] if img.mode in ("RGBA", "LA") else None)
            img = bg
        else:
            img = img.convert("RGB")

        if target_bytes is None:
            img.save(out, "JPEG", optimize=True, quality=60)
            final_size = out.stat().st_size
            return {"orig_size": orig_size, "final_size": final_size, "target_met": True}

        best_bytes = None
        for scale in (1.0, 0.85, 0.7, 0.55, 0.4, 0.3, 0.2):
            cur = img
            if scale < 1.0:
                nw = max(64, int(img.width * scale))
                nh = max(64, int(img.height * scale))
                cur = img.resize((nw, nh), Image.Resampling.LANCZOS)

            lo, hi = 12, 92
            best_for_scale = None
            while lo <= hi:
                mid = (lo + hi) // 2
                buf = io.BytesIO()
                cur.save(buf, "JPEG", optimize=True, quality=mid)
                data = buf.getvalue()
                if best_bytes is None or len(data) < len(best_bytes):
                    best_bytes = data
                if len(data) <= target_bytes:
                    best_for_scale = data
                    lo = mid + 1
                else:
                    hi = mid - 1
            if best_for_scale is not None:
                out.write_bytes(best_for_scale)
                return {"orig_size": orig_size, "final_size": len(best_for_scale), "target_met": True}

        out.write_bytes(best_bytes)
        final_size = len(best_bytes)
        return {"orig_size": orig_size, "final_size": final_size, "target_met": final_size <= target_bytes}


# ---------- OCR ----------
async def ocr_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting_for_ocr"] = True
    await update.message.reply_text("🔍 Text extract karne ke liye ek image bhejein:")


async def process_ocr(update: Update, context: ContextTypes.DEFAULT_TYPE, photo):
    status = await update.message.reply_text("🔍 <b>Scanning image...</b>", parse_mode=ParseMode.HTML)
    path = TEMP_DIR / f"ocr_{update.effective_user.id}_{photo.file_id}.jpg"
    try:
        await download_tg_file(
            context.bot,
            photo,
            path,
            chat_id=update.effective_chat.id,
            message_id=update.message.message_id,
            status_msg=status,
        )
        import pytesseract
        text = await asyncio.get_running_loop().run_in_executor(
            None, lambda: pytesseract.image_to_string(Image.open(path)).strip()
        )
        await status.edit_text(text[:4000] if text else "⚠️ Image me koi text nahi mila.")
    except Exception as e:
        await status.edit_text(f"❌ <b>OCR failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        path.unlink(missing_ok=True)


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
        await upload_tg_file(
            context.bot,
            update.effective_chat.id,
            out_path,
            filename="webpage.pdf",
            caption=f"✅ PDF from {url}",
            parse_mode=None,
            reply_to_message_id=update.message.message_id,
            status_msg=status,
        )
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        out_path.unlink(missing_ok=True)


# ---------- Office Convert ----------
async def office_convert_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📝 PDF → Word (.docx)", callback_data="office:pdf2word"),
            InlineKeyboardButton("📄 Word → PDF", callback_data="office:word2pdf"),
        ]
    ])
    await update.message.reply_text(
        "📄 <b>Office Converter</b>\n<blockquote>Mode chunein (20MB/50MB+ files supported):</blockquote>",
        reply_markup=kb,
        parse_mode=ParseMode.HTML,
    )


async def office_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    mode = query.data.split(":", 1)[1]
    context.user_data["office_mode"] = mode
    label = "PDF" if mode == "pdf2word" else ".docx"
    await query.edit_message_text(f"✅ Mode: <b>{mode}</b>. Ab {label} file bhejein.", parse_mode=ParseMode.HTML)


def _office_convert_sync(in_path: str, out_path: str, mode: str):
    from docx import Document
    if mode == "pdf2word":
        d = Document()
        pdf = fitz.open(in_path)
        for i, page in enumerate(pdf, 1):
            d.add_heading(f"Page {i}", level=2)
            d.add_paragraph(page.get_text("text"))
        pdf.close()
        d.save(out_path)
    else:
        d = Document(in_path)
        text = "\n".join(p.text for p in d.paragraphs)
        pdf = fitz.open()
        page = pdf.new_page()
        page.insert_textbox(fitz.Rect(36, 36, 559, 806), text or "(Empty document)", fontsize=11)
        pdf.save(out_path)
        pdf.close()


async def process_office_doc(update: Update, context: ContextTypes.DEFAULT_TYPE, doc):
    mode = context.user_data.pop("office_mode", None)
    status = await update.message.reply_text("📄 <b>Converting...</b>", parse_mode=ParseMode.HTML)
    uid = update.effective_user.id
    stem = Path(doc.file_name or "file").stem
    in_path = TEMP_DIR / f"off_{uid}_{doc.file_id}_{doc.file_name or 'doc'}"
    out_path = TEMP_DIR / f"{stem}.{'docx' if mode == 'pdf2word' else 'pdf'}"
    try:
        await download_tg_file(
            context.bot,
            doc,
            in_path,
            chat_id=update.effective_chat.id,
            message_id=update.message.message_id,
            status_msg=status,
        )
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _office_convert_sync, str(in_path), str(out_path), mode)
        await upload_tg_file(
            context.bot,
            update.effective_chat.id,
            out_path,
            filename=out_path.name,
            caption="✅ Converted!",
            parse_mode=None,
            reply_to_message_id=update.message.message_id,
            status_msg=status,
        )
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        in_path.unlink(missing_ok=True)
        out_path.unlink(missing_ok=True)


# ---------- Compress PDF & Image (Target Size Limit in KB / MB) ----------
async def compress_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    for key in (*_COMPRESS_FLAGS, "office_mode", "waiting_for_extract_img", "waiting_for_remove_page"):
        context.user_data.pop(key, None)

    if context.args:
        raw = " ".join(context.args)
        parsed = parse_size_limit(raw)
        if not parsed:
            return await update.message.reply_text(
                f"⚠️ Valid size limit likhein (10 KB se {MAX_FILE_SIZE_MB} MB).\n"
                "<blockquote>Examples:\n"
                "<code>/compress 500 KB</code>\n"
                "<code>/compress 2 MB</code>\n"
                "<code>/compress 1.5mb</code></blockquote>",
                parse_mode=ParseMode.HTML,
            )
        context.user_data["compress_target_bytes"] = parsed
        context.user_data["waiting_for_compress"] = True
        has_last_pdf = bool(context.user_data.get("last_pdf"))
        return await update.message.reply_text(
            f"🗜️ <b>Target Limit Set: {_label_for_target(parsed)}</b>\n\n"
            "<blockquote>Ab apni <b>PDF</b> ya <b>Image</b> bhejein (20MB/50MB+ files bhi supported hain!).</blockquote>",
            reply_markup=_ready_compress_kb(has_last_pdf),
            parse_mode=ParseMode.HTML,
        )

    await update.message.reply_text(
        "🗜️ <b>PDF & Image Compressor</b>\n\n"
        "<blockquote>Target size limit chunein — jitna <b>KB</b> ya <b>MB</b> ki file chahiye:\n"
        "• Niche preset button dabayein\n"
        "• Ya <b>Custom Size</b> se apni limit set karein\n"
        "• Shortcut: <code>/compress 500 KB</code> ya <code>/compress 2 MB</code>\n\n"
        f"<i>Max file support: {MAX_FILE_SIZE_MB} MB</i></blockquote>",
        reply_markup=_compress_menu_kb(),
        parse_mode=ParseMode.HTML,
    )


async def compress_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "cmp_cancel":
        for key in _COMPRESS_FLAGS:
            context.user_data.pop(key, None)
        return await query.edit_message_text("❌ Compressor cancelled.")

    if data == "cmp_menu":
        context.user_data.pop("waiting_for_compress", None)
        context.user_data.pop("waiting_for_compress_size", None)
        return await query.edit_message_text(
            "🗜️ <b>PDF & Image Compressor</b>\n\n"
            "<blockquote>Target size limit chunein (KB ya MB):</blockquote>",
            reply_markup=_compress_menu_kb(),
            parse_mode=ParseMode.HTML,
        )

    if data == "cmp_custom":
        context.user_data.pop("waiting_for_compress", None)
        context.user_data["waiting_for_compress_size"] = True
        return await query.edit_message_text(
            "✏️ <b>Custom Target Size Bhejein</b>\n\n"
            "<blockquote>Size <b>KB</b> ya <b>MB</b> me likh kar bhejein:\n"
            "• <code>350 KB</code>\n"
            "• <code>750kb</code>\n"
            "• <code>1.5 MB</code>\n"
            "• <code>15 MB</code></blockquote>",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="cmp_cancel")]]),
            parse_mode=ParseMode.HTML,
        )

    if data == "cmp_last_pdf":
        last_pdf = context.user_data.get("last_pdf")
        last_meta = context.user_data.get("last_pdf_meta") or {}
        if not last_pdf:
            return await query.edit_message_text("⚠️ Koi pichli PDF nahi mili. Kripya nayi PDF bhejein.")
        context.user_data["waiting_for_compress"] = False
        await query.edit_message_text("🗜️ <b>Starting compression...</b>", parse_mode=ParseMode.HTML)
        return await process_compress_pdf(
            update,
            context,
            last_pdf,
            src_chat_id=last_meta.get("chat_id", update.effective_chat.id),
            src_message_id=last_meta.get("message_id"),
            reply_to_message_id=None,
        )

    if data.startswith("cmp_set:"):
        token = data.split(":", 1)[1]
        if token == "auto":
            target_bytes = None
        else:
            target_bytes = parse_size_limit(token)
        context.user_data["compress_target_bytes"] = target_bytes
        context.user_data["waiting_for_compress_size"] = False
        context.user_data["waiting_for_compress"] = True
        has_last_pdf = bool(context.user_data.get("last_pdf"))
        return await query.edit_message_text(
            f"✅ <b>Target Limit: {_label_for_target(target_bytes)}</b>\n\n"
            "<blockquote>Ab apni <b>PDF</b> ya <b>Image</b> bhejein (20MB/50MB+ files bhi supported hain!).</blockquote>",
            reply_markup=_ready_compress_kb(has_last_pdf),
            parse_mode=ParseMode.HTML,
        )


async def handle_compress_size_text(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> bool:
    if not context.user_data.get("waiting_for_compress_size"):
        return False
    parsed = parse_size_limit(text)
    if not parsed:
        await update.message.reply_text(
            f"⚠️ Galat format! Size <b>KB</b> ya <b>MB</b> me likhein (10 KB - {MAX_FILE_SIZE_MB} MB).\n"
            "<blockquote>Examples: <code>300 KB</code>, <code>1.5 MB</code>, <code>25 MB</code></blockquote>",
            parse_mode=ParseMode.HTML,
        )
        return True
    context.user_data["waiting_for_compress_size"] = False
    context.user_data["compress_target_bytes"] = parsed
    context.user_data["waiting_for_compress"] = True
    has_last_pdf = bool(context.user_data.get("last_pdf"))
    await update.message.reply_text(
        f"✅ <b>Custom Limit Set: {_label_for_target(parsed)}</b>\n\n"
        "<blockquote>Ab apni <b>PDF</b> ya <b>Image</b> bhejein!</blockquote>",
        reply_markup=_ready_compress_kb(has_last_pdf),
        parse_mode=ParseMode.HTML,
    )
    return True


async def process_compress_pdf(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    doc,
    src_chat_id: int = None,
    src_message_id: int = None,
    reply_to_message_id: int = None,
):
    target_bytes = context.user_data.get("compress_target_bytes")
    chat_id = update.effective_chat.id
    msg = update.effective_message
    uid = update.effective_user.id
    orig_name = doc.file_name or "document.pdf"
    stem = Path(orig_name).stem
    in_path = TEMP_DIR / f"cmppdf_{uid}_{doc.file_id}.pdf"
    out_path = TEMP_DIR / f"{stem}_compressed.pdf"

    status = await msg.reply_text(
        f"📥 <b>Downloading PDF...</b>\n<blockquote>Target: <b>{_label_for_target(target_bytes)}</b></blockquote>",
        parse_mode=ParseMode.HTML,
    )
    try:
        await download_tg_file(
            context.bot,
            doc,
            in_path,
            chat_id=src_chat_id if src_chat_id is not None else chat_id,
            message_id=src_message_id if src_message_id is not None else (update.message.message_id if update.message else None),
            status_msg=status,
        )
        await status.edit_text(
            f"🗜️ <b>Compressing PDF...</b>\n"
            f"<blockquote>Original: <b>{format_size(in_path.stat().st_size)}</b>\n"
            f"Target: <b>{_label_for_target(target_bytes)}</b></blockquote>",
            parse_mode=ParseMode.HTML,
        )
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(
            None, _compress_pdf_to_target_sync, str(in_path), str(out_path), target_bytes
        )
        orig_sz = result["orig_size"]
        final_sz = result["final_size"]
        saved_pct = ((orig_sz - final_sz) / orig_sz * 100) if orig_sz > 0 else 0
        target_line = ""
        if target_bytes is not None:
            if result["target_met"]:
                target_line = f"\n🎯 Target: <b>{format_size(target_bytes)}</b> (Achieved ✅)"
            else:
                target_line = f"\n⚠️ Target: <b>{format_size(target_bytes)}</b> (Best possible size)"
        caption = (
            f"🗜️ <b>PDF Compressed!</b>\n"
            f"<blockquote>📦 Before: <b>{format_size(orig_sz)}</b>\n"
            f"📉 After: <b>{format_size(final_sz)}</b> ({saved_pct:.1f}% saved)"
            f"{target_line}</blockquote>"
        )
        await upload_tg_file(
            context.bot,
            chat_id,
            out_path,
            filename=out_path.name,
            caption=caption,
            parse_mode=ParseMode.HTML,
            reply_to_message_id=reply_to_message_id if reply_to_message_id is not None else (update.message.message_id if update.message else None),
            status_msg=status,
        )
        await status.delete()
    except Exception as e:
        try:
            await status.edit_text(f"❌ <b>Compression failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
        except Exception:
            pass
    finally:
        in_path.unlink(missing_ok=True)
        out_path.unlink(missing_ok=True)


async def process_compress(update: Update, context: ContextTypes.DEFAULT_TYPE, media_obj, filename: str = None):
    target_bytes = context.user_data.get("compress_target_bytes")
    status = await update.message.reply_text("🗜️ <b>Compressing image...</b>", parse_mode=ParseMode.HTML)
    ext = Path(filename).suffix if filename else ".jpg"
    in_path = TEMP_DIR / f"cmp_{update.effective_user.id}_{media_obj.file_id}{ext}"
    out_path = TEMP_DIR / f"cmp_{update.effective_user.id}_{media_obj.file_id}_min.jpg"
    try:
        await download_tg_file(
            context.bot,
            media_obj,
            in_path,
            chat_id=update.effective_chat.id,
            message_id=update.message.message_id,
            status_msg=status,
        )
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(
            None, _compress_image_to_target_sync, str(in_path), str(out_path), target_bytes
        )
        orig_sz = result["orig_size"]
        final_sz = result["final_size"]
        target_line = ""
        if target_bytes is not None:
            if result["target_met"]:
                target_line = f"\n🎯 Target: <b>{format_size(target_bytes)}</b> (Achieved ✅)"
            else:
                target_line = f"\n⚠️ Target: <b>{format_size(target_bytes)}</b> (Best possible size)"
        caption = (
            f"🗜️ <b>Image Compressed!</b>\n"
            f"<blockquote>📦 {format_size(orig_sz)} → <b>{format_size(final_sz)}</b>{target_line}</blockquote>"
        )
        out_name = f"{Path(filename).stem}_compressed.jpg" if filename else "compressed.jpg"
        await upload_tg_file(
            context.bot,
            update.effective_chat.id,
            out_path,
            filename=out_name,
            caption=caption,
            parse_mode=ParseMode.HTML,
            reply_to_message_id=update.message.message_id,
            status_msg=status,
        )
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ <b>Compression failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        in_path.unlink(missing_ok=True)
        out_path.unlink(missing_ok=True)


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
    status = await update.message.reply_text("📥 <b>Downloading image...</b>", parse_mode=ParseMode.HTML)
    try:
        await download_tg_file(
            context.bot,
            photo,
            in_path,
            chat_id=update.effective_chat.id,
            message_id=update.message.message_id,
            status_msg=status,
        )
        await status.edit_text(f"🖼️ <b>Converting to {fmt}...</b>", parse_mode=ParseMode.HTML)
        img = Image.open(in_path)
        if fmt == "JPEG":
            img = img.convert("RGB")
        img.save(out_path, fmt)
        await upload_tg_file(
            context.bot,
            update.effective_chat.id,
            out_path,
            filename=out_path.name,
            caption=f"✅ Converted to {fmt}!",
            parse_mode=None,
            reply_to_message_id=update.message.message_id,
            status_msg=status,
        )
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        in_path.unlink(missing_ok=True)
        out_path.unlink(missing_ok=True)


# ---------- Image Lock (Password-protected PDF) ----------
async def img_lock_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting_for_img_lock"] = True
    await update.message.reply_text("🔒 Lock karne ke liye image bhejein:")


async def process_img_lock(update: Update, context: ContextTypes.DEFAULT_TYPE, photo):
    path = TEMP_DIR / f"imglock_{update.effective_user.id}_{photo.file_id}.jpg"
    status = await update.message.reply_text("📥 <b>Downloading image...</b>", parse_mode=ParseMode.HTML)
    await download_tg_file(
        context.bot,
        photo,
        path,
        chat_id=update.effective_chat.id,
        message_id=update.message.message_id,
        status_msg=status,
    )
    context.user_data["img_lock_path"] = str(path)
    context.user_data["waiting_for_img_lock_pwd"] = True
    await status.edit_text("🔑 Password bhejein (image encrypted PDF me save hogi):")


async def process_img_lock_pwd(update: Update, context: ContextTypes.DEFAULT_TYPE, password: str):
    in_path = context.user_data.pop("img_lock_path", None)
    if not in_path or not Path(in_path).exists():
        return await update.message.reply_text("⚠️ Pehle /imglock se image bhejein.")
    out_path = TEMP_DIR / f"locked_image_{update.effective_user.id}.pdf"
    status = await update.message.reply_text("🔒 <b>Locking image...</b>", parse_mode=ParseMode.HTML)
    try:
        img_doc = fitz.open(in_path)
        pdf_bytes = img_doc.convert_to_pdf()
        img_doc.close()
        pdf = fitz.open("pdf", pdf_bytes)
        pdf.save(str(out_path), encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw=password, user_pw=password)
        pdf.close()
        await upload_tg_file(
            context.bot,
            update.effective_chat.id,
            out_path,
            filename="locked_image.pdf",
            caption="🔒 Image locked in PDF!",
            parse_mode=None,
            reply_to_message_id=update.message.message_id,
            status_msg=status,
        )
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        Path(in_path).unlink(missing_ok=True)
        out_path.unlink(missing_ok=True)


# ---------- Extract Images from PDF ----------
async def extract_images_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting_for_extract_img"] = True
    await update.message.reply_text("📂 Embedded images nikalne ke liye PDF bhejein (20MB/50MB+ supported):")


def _extract_images_sync(in_path: str, zip_path: str) -> int:
    pdf = fitz.open(in_path)
    count = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for p_idx, page in enumerate(pdf, 1):
            for img_idx, img in enumerate(page.get_images(full=True), 1):
                base = pdf.extract_image(img[0])
                zf.writestr(f"p{p_idx}_img{img_idx}.{base.get('ext', 'png')}", base["image"])
                count += 1
    pdf.close()
    return count


async def process_extract_images(update: Update, context: ContextTypes.DEFAULT_TYPE, doc):
    status = await update.message.reply_text("📥 <b>Downloading PDF...</b>", parse_mode=ParseMode.HTML)
    in_path = TEMP_DIR / f"ext_{update.effective_user.id}_{doc.file_id}.pdf"
    zip_path = TEMP_DIR / f"ext_{update.effective_user.id}_{doc.file_id}.zip"
    try:
        await download_tg_file(
            context.bot,
            doc,
            in_path,
            chat_id=update.effective_chat.id,
            message_id=update.message.message_id,
            status_msg=status,
        )
        await status.edit_text("📂 <b>Extracting images...</b>", parse_mode=ParseMode.HTML)
        count = await asyncio.get_running_loop().run_in_executor(
            None, _extract_images_sync, str(in_path), str(zip_path)
        )
        if count == 0:
            return await status.edit_text("ℹ️ Is PDF me koi embedded image nahi mili.")
        await upload_tg_file(
            context.bot,
            update.effective_chat.id,
            zip_path,
            filename="extracted_images.zip",
            caption=f"✅ {count} images extracted!",
            parse_mode=None,
            reply_to_message_id=update.message.message_id,
            status_msg=status,
        )
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        in_path.unlink(missing_ok=True)
        zip_path.unlink(missing_ok=True)


# ---------- Remove Page ----------
async def remove_page_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting_for_remove_page"] = True
    await update.message.reply_text("🗑️ Page delete karne ke liye PDF bhejein (20MB/50MB+ supported):")


async def process_remove_page_pdf(update: Update, context: ContextTypes.DEFAULT_TYPE, doc):
    status = await update.message.reply_text("📥 <b>Downloading PDF...</b>", parse_mode=ParseMode.HTML)
    path = TEMP_DIR / f"rm_{update.effective_user.id}_{doc.file_id}.pdf"
    try:
        await download_tg_file(
            context.bot,
            doc,
            path,
            chat_id=update.effective_chat.id,
            message_id=update.message.message_id,
            status_msg=status,
        )
        context.user_data["remove_page_path"] = str(path)
        context.user_data["remove_page_name"] = doc.file_name or "document.pdf"
        context.user_data["waiting_for_remove_page_num"] = True
        await status.edit_text("Kaunse page number delete karna hai? (e.g. `2` ya `2,4`):")
    except Exception as e:
        path.unlink(missing_ok=True)
        await status.edit_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)


def _remove_pages_sync(in_path: str, out_path: str, nums: list):
    pdf = fitz.open(in_path)
    for n in nums:
        if 0 <= n < len(pdf):
            pdf.delete_page(n)
    pdf.save(out_path, deflate=True, garbage=3)
    pdf.close()


async def process_remove_page_num(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str):
    in_path = context.user_data.pop("remove_page_path", None)
    name = context.user_data.pop("remove_page_name", "document.pdf")
    if not in_path or not Path(in_path).exists():
        return await update.message.reply_text("⚠️ Pehle /removepage se PDF bhejein.")
    out_path = TEMP_DIR / f"{Path(name).stem}_edited.pdf"
    status = await update.message.reply_text("🗑️ <b>Removing pages...</b>", parse_mode=ParseMode.HTML)
    try:
        nums = sorted({int(x.strip()) - 1 for x in text.split(",") if x.strip().isdigit()}, reverse=True)
        await asyncio.get_running_loop().run_in_executor(
            None, _remove_pages_sync, in_path, str(out_path), nums
        )
        await upload_tg_file(
            context.bot,
            update.effective_chat.id,
            out_path,
            filename=out_path.name,
            caption="✅ Pages removed!",
            parse_mode=None,
            reply_to_message_id=update.message.message_id,
            status_msg=status,
        )
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        Path(in_path).unlink(missing_ok=True)
        out_path.unlink(missing_ok=True)


# ---------- Text to PDF ----------
async def text2pdf_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting_for_text2pdf"] = True
    await update.message.reply_text("📝 Wo text bhejein jise PDF me badalna hai:")


async def process_text2pdf(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str):
    out_path = TEMP_DIR / f"text_{update.effective_user.id}.pdf"
    status = await update.message.reply_text("📝 <b>Creating PDF...</b>", parse_mode=ParseMode.HTML)
    try:
        pdf = fitz.open()
        page = pdf.new_page()
        page.insert_textbox(fitz.Rect(36, 36, 559, 806), text, fontsize=11)
        pdf.save(str(out_path))
        pdf.close()
        await upload_tg_file(
            context.bot,
            update.effective_chat.id,
            out_path,
            filename="notes.pdf",
            caption="✅ Text converted to PDF!",
            parse_mode=None,
            reply_to_message_id=update.message.message_id,
            status_msg=status,
        )
        await status.delete()
    except Exception as e:
        await status.edit_text(f"❌ <b>Failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        out_path.unlink(missing_ok=True)
