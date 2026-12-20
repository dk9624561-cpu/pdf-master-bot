import asyncio
import logging
import os
import time
from pathlib import Path
import httpx
from dotenv import load_dotenv
from telegram.constants import ParseMode
from telegram.error import BadRequest, NetworkError, TimedOut

logger = logging.getLogger("TGFiles")
load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
API_ID = os.getenv("API_ID")
API_HASH = os.getenv("API_HASH")

MAX_FILE_SIZE_MB = 2000
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024
BOT_API_DOWNLOAD_LIMIT_BYTES = 20 * 1024 * 1024
BOT_API_UPLOAD_LIMIT_BYTES = 45 * 1024 * 1024  # Safe buffer below Telegram's 50 MB Bot API limit
MTPROTO_LIVE_UPLOAD_MIN_BYTES = 1 * 1024 * 1024  # Use MTProto above 1 MB for real live upload % progress
MTPROTO_SESSION_PATH = str(Path(__file__).parent.parent / "mtproto_helper")

_mtproto_client = None
_mtproto_lock = asyncio.Lock()


def format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    kb = num_bytes / 1024
    if kb < 1024:
        return f"{kb:.1f} KB" if kb < 10 else f"{kb:.0f} KB"
    mb = kb / 1024
    return f"{mb:.2f} MB" if mb < 10 else f"{mb:.1f} MB"


def _progress_bar(current: int, total: int, width: int = 10) -> str:
    if total <= 0:
        return ""
    frac = min(max(current / total, 0.0), 1.0)
    filled = int(frac * width)
    return "█" * filled + "░" * (width - filled)


def _has_mtproto_creds() -> bool:
    return bool((os.getenv("API_ID") or API_ID) and (os.getenv("API_HASH") or API_HASH))


def _make_progress_updater(status_msg, label: str, total: int, min_interval: float = 2.5):
    state = {"last_edit": 0.0, "start": time.monotonic()}

    async def update_progress(current: int, force: bool = False):
        if not status_msg:
            return
        now = time.monotonic()
        if not force and (now - state["last_edit"]) < min_interval:
            return
        state["last_edit"] = now
        elapsed = max(now - state["start"], 0.1)
        speed = current / elapsed
        if total > 0:
            pct = min(current / total * 100, 100.0)
            bar = _progress_bar(current, total)
            text = (
                f"{label}\n"
                f"<blockquote>{bar} <b>{pct:.1f}%</b>\n"
                f"{format_size(current)} / {format_size(total)} • {format_size(int(speed))}/s</blockquote>"
            )
        else:
            text = (
                f"{label}\n"
                f"<blockquote>{format_size(current)} • {format_size(int(speed))}/s</blockquote>"
            )
        try:
            await status_msg.edit_text(text, parse_mode=ParseMode.HTML)
        except Exception:
            pass

    return update_progress


async def get_mtproto_client():
    global _mtproto_client
    async with _mtproto_lock:
        if _mtproto_client is None:
            bot_token = os.getenv("BOT_TOKEN") or BOT_TOKEN
            api_id = os.getenv("API_ID") or API_ID
            api_hash = os.getenv("API_HASH") or API_HASH
            if not api_id or not api_hash:
                raise RuntimeError("20MB/50MB+ files ke liye .env me API_ID aur API_HASH add karein.")
            if not bot_token:
                raise RuntimeError("BOT_TOKEN missing in .env.")
            from telethon import TelegramClient
            _mtproto_client = TelegramClient(
                MTPROTO_SESSION_PATH,
                int(api_id),
                api_hash,
                receive_updates=False,
                request_retries=5,
                connection_retries=5,
            )
            await _mtproto_client.start(bot_token=bot_token)
        elif not _mtproto_client.is_connected():
            await _mtproto_client.connect()
        return _mtproto_client


async def fetch_mtproto_message(mtproto, chat_id: int, message_id: int):
    target_entity = chat_id if str(chat_id).startswith("-100") else None
    tg_msg = None
    try:
        tg_msg = await mtproto.get_messages(target_entity, ids=message_id)
    except Exception:
        tg_msg = None
    if not tg_msg and target_entity is None and chat_id is not None:
        try:
            tg_msg = await mtproto.get_messages(chat_id, ids=message_id)
        except Exception:
            tg_msg = None
    if not tg_msg:
        raise RuntimeError("Large file ko MTProto se fetch nahi kiya ja saka.")
    return tg_msg


async def download_tg_file(
    bot,
    tg_obj,
    dest_path: Path,
    chat_id: int = None,
    message_id: int = None,
    file_size: int = None,
    status_msg=None,
    progress_label: str = None,
) -> Path:
    dest_path = Path(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    size = file_size if file_size is not None else (getattr(tg_obj, "file_size", 0) or 0)

    if size > MAX_FILE_SIZE_BYTES:
        raise ValueError(f"File {MAX_FILE_SIZE_MB} MB se badi hai!")

    label = progress_label or "📥 <b>Downloading...</b>"
    use_mtproto = size > BOT_API_DOWNLOAD_LIMIT_BYTES

    if not use_mtproto:
        try:
            tg_file = await bot.get_file(tg_obj.file_id, read_timeout=300, write_timeout=300, connect_timeout=60)
            file_url = tg_file.file_path
            if file_url and file_url.startswith(("http://", "https://")):
                timeout = httpx.Timeout(300.0, connect=60.0)
                async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                    async with client.stream("GET", file_url) as resp:
                        resp.raise_for_status()
                        total = size or int(resp.headers.get("content-length") or 0)
                        updater = _make_progress_updater(status_msg, label, total)
                        await updater(0, force=True)
                        downloaded = 0
                        with open(dest_path, "wb") as f:
                            async for chunk in resp.aiter_bytes(chunk_size=65536):
                                f.write(chunk)
                                downloaded += len(chunk)
                                await updater(downloaded)
                        await updater(downloaded, force=True)
            else:
                await tg_file.download_to_drive(
                    custom_path=str(dest_path),
                    read_timeout=300,
                    write_timeout=300,
                    connect_timeout=60,
                )
            return dest_path
        except BadRequest as e:
            if "too big" in str(e).lower():
                use_mtproto = True
            else:
                raise
        except (TimedOut, NetworkError, httpx.HTTPError):
            use_mtproto = True

    if use_mtproto:
        if not message_id:
            raise RuntimeError("Large file download ke liye message reference nahi mila. Kripya file dobara bhejein.")
        mtproto = await get_mtproto_client()
        tg_msg = await fetch_mtproto_message(mtproto, chat_id, message_id)
        total_size = size or getattr(getattr(tg_msg, "file", None), "size", 0) or 0
        updater = _make_progress_updater(status_msg, label, total_size)
        await updater(0, force=True)
        if tg_msg.media:
            downloaded = 0
            with open(dest_path, "wb") as f:
                async for chunk in mtproto.iter_download(tg_msg.media, request_size=524288):
                    f.write(chunk)
                    downloaded += len(chunk)
                    await updater(downloaded)
            await updater(downloaded, force=True)
        else:
            await mtproto.download_media(tg_msg, file=str(dest_path))
        if not dest_path.exists():
            raise RuntimeError("Large file download complete nahi ho saka.")

    return dest_path


def _ptb_parse_mode_to_telethon(parse_mode):
    if not parse_mode:
        return None
    pm = str(parse_mode).lower()
    if pm == "html":
        return "html"
    if pm in ("markdown", "markdownv2", "md"):
        return "md"
    return None


async def upload_tg_file(
    bot,
    chat_id: int,
    file_path: Path,
    filename: str = None,
    caption: str = "",
    parse_mode: str = ParseMode.HTML,
    reply_to_message_id: int = None,
    as_type: str = "document",
    status_msg=None,
    progress_label: str = None,
):
    file_path = Path(file_path)
    if not file_path.exists():
        raise FileNotFoundError(f"Output file not found: {file_path}")

    size = file_path.stat().st_size
    if size > MAX_FILE_SIZE_BYTES:
        raise ValueError(f"Output file {MAX_FILE_SIZE_MB} MB se badi hai!")

    out_name = filename or file_path.name
    label = progress_label or "📤 <b>Uploading...</b>"
    must_use_mtproto = size > BOT_API_UPLOAD_LIMIT_BYTES
    prefer_mtproto = (
        status_msg is not None
        and size > MTPROTO_LIVE_UPLOAD_MIN_BYTES
        and _has_mtproto_creds()
    )
    use_mtproto = must_use_mtproto or prefer_mtproto

    if use_mtproto:
        try:
            from telethon.tl.types import DocumentAttributeFilename
            mtproto = await get_mtproto_client()
            if reply_to_message_id:
                try:
                    await fetch_mtproto_message(mtproto, chat_id, reply_to_message_id)
                except Exception:
                    pass
            updater = _make_progress_updater(status_msg, label, size)
            await updater(0, force=True)
            upload_state = {"last_sched": 0.0, "task": None}

            def _on_upload_progress(cur: int, tot: int):
                now = time.monotonic()
                if (now - upload_state["last_sched"]) < 2.5:
                    return
                if upload_state["task"] and not upload_state["task"].done():
                    return
                upload_state["last_sched"] = now
                upload_state["task"] = asyncio.create_task(updater(cur))

            input_file = await mtproto.upload_file(
                str(file_path),
                file_name=out_name,
                part_size_kb=512,
                progress_callback=_on_upload_progress,
            )
            if upload_state["task"] and not upload_state["task"].done():
                upload_state["task"].cancel()
            await updater(size, force=True)
            send_kwargs = {
                "entity": chat_id,
                "file": input_file,
                "caption": caption or None,
                "parse_mode": _ptb_parse_mode_to_telethon(parse_mode) if caption else None,
                "reply_to": reply_to_message_id,
                "attributes": [DocumentAttributeFilename(out_name)],
                "force_document": as_type == "document",
            }
            if as_type == "video":
                send_kwargs["supports_streaming"] = True
            return await mtproto.send_file(**send_kwargs)
        except Exception as exc:
            logger.warning("MTProto live upload failed (size=%d, must=%s): %s", size, must_use_mtproto, exc)
            if must_use_mtproto:
                raise
            # Fall back to Bot API if optional MTProto live upload fails for <= 45 MB

    if status_msg:
        updater = _make_progress_updater(status_msg, label, size)
        await updater(0, force=True)

    try:
        with open(file_path, "rb") as f:
            kwargs = {
                "chat_id": chat_id,
                "caption": caption or None,
                "parse_mode": parse_mode if caption else None,
                "reply_to_message_id": reply_to_message_id,
                "read_timeout": 600,
                "write_timeout": 600,
                "connect_timeout": 60,
                "pool_timeout": 60,
            }
            if as_type == "video":
                res = await bot.send_video(video=f, filename=out_name, supports_streaming=True, **kwargs)
            elif as_type == "audio":
                res = await bot.send_audio(audio=f, filename=out_name, **kwargs)
            else:
                res = await bot.send_document(document=f, filename=out_name, **kwargs)
        if status_msg:
            await updater(size, force=True)
        return res
    except (BadRequest, TimedOut, NetworkError) as e:
        if isinstance(e, BadRequest):
            msg = str(e).lower()
            if not ("too big" in msg or "413" in msg or "entity too large" in msg):
                raise
        if not _has_mtproto_creds():
            raise
        from telethon.tl.types import DocumentAttributeFilename
        mtproto = await get_mtproto_client()
        if reply_to_message_id:
            try:
                await fetch_mtproto_message(mtproto, chat_id, reply_to_message_id)
            except Exception:
                pass
        updater = _make_progress_updater(status_msg, label, size)
        await updater(0, force=True)
        fb_state = {"last_sched": 0.0, "task": None}

        def _on_fb_progress(cur: int, tot: int):
            now = time.monotonic()
            if (now - fb_state["last_sched"]) < 2.5:
                return
            if fb_state["task"] and not fb_state["task"].done():
                return
            fb_state["last_sched"] = now
            fb_state["task"] = asyncio.create_task(updater(cur))

        input_file = await mtproto.upload_file(
            str(file_path),
            file_name=out_name,
            part_size_kb=512,
            progress_callback=_on_fb_progress,
        )
        if fb_state["task"] and not fb_state["task"].done():
            fb_state["task"].cancel()
        await updater(size, force=True)
        send_kwargs = {
            "entity": chat_id,
            "file": input_file,
            "caption": caption or None,
            "parse_mode": _ptb_parse_mode_to_telethon(parse_mode) if caption else None,
            "reply_to": reply_to_message_id,
            "attributes": [DocumentAttributeFilename(out_name)],
            "force_document": as_type == "document",
        }
        if as_type == "video":
            send_kwargs["supports_streaming"] = True
        return await mtproto.send_file(**send_kwargs)
