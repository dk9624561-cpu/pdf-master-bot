import asyncio
import re
from pathlib import Path
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from hariom.tg_files import upload_tg_file

TEMP_DIR = Path(__file__).parent.parent / "temp_files"
TEMP_DIR.mkdir(parents=True, exist_ok=True)
URL_RE = re.compile(r"https?://(?:www\.)?(?:youtube\.com|youtu\.be|instagram\.com|twitter\.com|x\.com|facebook\.com|fb\.watch|pin\.it|pinterest\.com)/\S+", re.I)


async def handle_media_link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    text = update.message.text or ""
    m = URL_RE.search(text)
    if not m:
        return False
    context.user_data["media_url"] = m.group(0)
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🎬 Download Video", callback_data="dl_video"),
            InlineKeyboardButton("🎵 Download Audio", callback_data="dl_audio"),
        ]
    ])
    await update.message.reply_text("📥 <b>Media link detected!</b> Format chunein:", reply_markup=kb, parse_mode=ParseMode.HTML)
    return True


def _download_sync(url: str, out_tmpl: str, audio_only: bool) -> str:
    import yt_dlp
    opts = {
        "outtmpl": out_tmpl,
        "quiet": True,
        "no_warnings": True,
        "format": "bestaudio/best" if audio_only else "best",
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        return ydl.prepare_filename(info)


async def download_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    url = context.user_data.get("media_url")
    if not url:
        return await query.edit_message_text("⚠️ Link expire ho gaya, dobara bhejein.")
    audio_only = query.data == "dl_audio"
    await query.edit_message_text("📥 <b>Downloading media...</b>", parse_mode=ParseMode.HTML)
    out_tmpl = str(TEMP_DIR / f"media_{query.from_user.id}_%(id)s.%(ext)s")
    out_file = None
    try:
        out_file = await asyncio.get_running_loop().run_in_executor(None, _download_sync, url, out_tmpl, audio_only)
        await upload_tg_file(
            context.bot,
            query.message.chat_id,
            Path(out_file),
            filename=Path(out_file).name,
            parse_mode=None,
            as_type="audio" if audio_only else "video",
            status_msg=query.message,
        )
        await query.message.delete()
    except Exception as e:
        await query.edit_message_text(f"❌ <b>Download failed:</b> <code>{e}</code>", parse_mode=ParseMode.HTML)
    finally:
        if out_file and Path(out_file).exists():
            Path(out_file).unlink()
