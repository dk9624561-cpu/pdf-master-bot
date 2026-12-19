import os
import sys
import logging
import asyncio
import warnings
from pathlib import Path
from dotenv import load_dotenv

warnings.filterwarnings("ignore", category=RuntimeWarning)

if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
if sys.stderr and hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8')

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup, BotCommand
)
from telegram.constants import ParseMode
from telegram.ext import (
    ApplicationBuilder, CommandHandler, MessageHandler, 
    CallbackQueryHandler, ContextTypes, filters
)

# ==========================================
# 🔥 ALL IMPORTS
# ==========================================
from pdf_converter import convert_pdf_to_4in1
from pdf_to_image import img_command, process_pdf_to_zip
from pdf_tools import (merge_command, handle_merge_docs, merge_callback,
                       split_command, process_pdf_split,
                       topdf_command, handle_topdf_photos, topdf_callback)

from hariom.pdf_to_html import html_command, process_pdf_to_html 

from hariom.extra_features import (
    set_lang_command, lang_callback, feedback_command, handle_feedback_text,
    privacy_command, lock_command, process_pdf_lock, 
    unlock_command, process_pdf_unlock, 
    watermark_command, process_pdf_watermark
)

from hariom.advanced_tools import (
    ocr_command, process_ocr,
    link2pdf_command, process_link2pdf,
    office_convert_command, office_callback, process_office_doc,
    compress_command, process_compress,
    img_convert_command, process_img_convert, format_callback,
    img_lock_command, process_img_lock, process_img_lock_pwd,
    extract_images_command, process_extract_images,
    remove_page_command, process_remove_page_pdf, process_remove_page_num,
    text2pdf_command, process_text2pdf
)

# 🔥 NAYE IMPORTS (Media & Refer)
from hariom.media_downloader import handle_media_link, download_callback
from hariom.refer_earn import refer_command, refer_callback

from hariom.emoji import (
    em, ptb_btn,
    EMOJI_PDF, EMOJI_FOLDER, EMOJI_DOWNLOAD, EMOJI_UPLOAD, EMOJI_FILE,
    EMOJI_ROCKET, EMOJI_FIRE, EMOJI_STAR, EMOJI_CROWN, EMOJI_SHIELD,
    EMOJI_MONEY, EMOJI_CHECK, EMOJI_CROSS, EMOJI_WARNING, EMOJI_INFO,
    EMOJI_LOCK, EMOJI_HOME, EMOJI_BACK, EMOJI_SETTINGS, EMOJI_SEARCH,
    EMOJI_USER, EMOJI_TRASH, EMOJI_EDIT
)

from hariom.plan import plan_command
from hariom.start_menu import animated_start_command

from auth import (
    auth, get_auth_success_msg, get_deauth_success_msg, 
    get_owner_only_msg, notify_owner_new_user
)
import broadcast
import fitz

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
API_ID = os.getenv("API_ID")
API_HASH = os.getenv("API_HASH")
MAX_FILE_SIZE_MB = 2000
MTPROTO_SESSION_PATH = str(Path(__file__).parent / "mtproto_helper")
TEMP_DIR = Path(__file__).parent / "temp_files"
TEMP_DIR.mkdir(parents=True, exist_ok=True)

_mtproto_client = None
_mtproto_lock = asyncio.Lock()


async def get_mtproto_client():
    global _mtproto_client
    async with _mtproto_lock:
        if _mtproto_client is None:
            if not API_ID or not API_HASH:
                raise RuntimeError("50MB+ files ke liye .env me API_ID aur API_HASH add karein.")
            from telethon import TelegramClient
            _mtproto_client = TelegramClient(
                MTPROTO_SESSION_PATH,
                int(API_ID),
                API_HASH,
                receive_updates=False,
                request_retries=5,
                connection_retries=5,
            )
            await _mtproto_client.start(bot_token=BOT_TOKEN)
        elif not _mtproto_client.is_connected():
            await _mtproto_client.connect()
        return _mtproto_client


async def fetch_mtproto_message(mtproto, chat_id: int, message_id: int):
    target_entity = chat_id if str(chat_id).startswith("-100") else None
    tg_msg = await mtproto.get_messages(target_entity, ids=message_id)
    if not tg_msg:
        raise RuntimeError("Large file ko MTProto se fetch nahi kiya ja saka.")
    return tg_msg

FORCE_JOIN_LINK = "https://t.me/+x4uPyfW_bQgyODM1"
FORCE_JOIN_CHANNEL = -1005622343213

user_preferences = {}
STARTED_USERS = set()

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger("PDF4in1Bot")

# ==========================================
# 🛡️ FORCE JOIN FUNCTIONS
# ==========================================
def get_force_join_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📢 Join Channel", url=FORCE_JOIN_LINK)],
        [InlineKeyboardButton("✅ Try Again", callback_data="check_join")]
    ])

async def check_channel_membership(bot, user_id):
    return True

# ==========================================
# 🛡️ AUTH DECORATOR
# ==========================================
def require_auth(func):
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user_id = update.effective_user.id
        
        if user_id != auth.owner_id:
            is_joined = await check_channel_membership(context.bot, user_id)
            if not is_joined:
                join_text = (
                    f"{em(EMOJI_WARNING, '⚠️')} <b>JOIN REQUIRED!</b>\n\n"
                    f"<blockquote>{em(EMOJI_SHIELD, '🛡️')} Is bot ko use karne ke liye aapko hamare channel join karna hoga.\n\n"
                    f"{em(EMOJI_ROCKET, '🚀')} Niche diye gaye button par click karke channel join karein aur fir <b>Try Again</b> dabayein.</blockquote>"
                )
                if update.callback_query:
                    await update.callback_query.answer("⚠️ Pehle channel join karein!", show_alert=True)
                    await update.callback_query.message.reply_text(join_text, reply_markup=get_force_join_keyboard(), parse_mode=ParseMode.HTML)
                else:
                    await update.message.reply_text(join_text, reply_markup=get_force_join_keyboard(), parse_mode=ParseMode.HTML)
                return

        if user_id != auth.owner_id:
            if not await auth.is_authorized(user_id):
                denied_text = (
                    f"{em(EMOJI_CROSS, '🚫')} <b>ACCESS DENIED</b>\n\n"
                    f"<blockquote>{em(EMOJI_WARNING, '⚠️')} <i>Aap is bot ko use karne ke liye authorized nahi hain.</i>\n"
                    f"{em(EMOJI_CROWN, '👑')} Kripya Bot Owner se sampark karein.</blockquote>"
                )
                if update.callback_query:
                    await update.callback_query.answer("🚫 Access Denied!", show_alert=True)
                else:
                    await update.message.reply_text(denied_text, parse_mode=ParseMode.HTML)
                return
                
        return await func(update, context, *args, **kwargs)
    return wrapper

# ==========================================
# 🤖 USER COMMANDS
# ==========================================
@require_auth
async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    text = (
        f"{em(EMOJI_INFO, '📖')} <b>MADAD AUR COMMANDS</b> {em(EMOJI_INFO, '📖')}\n\n"
        
        f"<b>👤 User Commands:</b>\n"
        f"<blockquote>"
        f"🚀 /start - Bot ko shuru karein\n"
        f"💎 /plan - Premium Plans dekhein\n"
        f"👤 /profile - Apni profile aur referral link\n"
        f"🎁 /refer - Refer & Earn program\n"
        f"🎛️ /layout - PDF format badlein\n"
        f"🆔 /id - Apni Telegram ID dekhein\n"
        f"🌐 /set_lang - Bhasha badlein\n"
        f"🛡️ /privacy - Privacy policy dekhein\n"
        f"📩 /feedback - Suggestion ya problem batayein"
        f"</blockquote>\n\n"
        
        f"<b>📄 PDF Tools:</b>\n"
        f"<blockquote>"
        f"🖼️ /img - PDF se HD Photos nikalye\n"
        f"🔗 /merge - PDFs jodein\n"
        f"✂️ /split - PDF todein\n"
        f"📄 /topdf - Photos ko PDF me badlein\n"
        f"🌐 /html - PDF se Webpage banayein\n"
        f"🔐 /lock - PDF par password lagayein\n"
        f"🔓 /unlock - PDF ka password hatayein\n"
        f"✍️ /watermark - PDF par Watermark lagayein"
        f"</blockquote>\n\n"
        
        f"<b>⚡ Advanced Tools:</b>\n"
        f"<blockquote>"
        f"🔍 /ocr - Image se text nikalye\n"
        f"🌐 /link2pdf - Link ko PDF banayein\n"
        f"📄 /office - Word↔PDF convert karein\n"
        f"🗜️ /compress - Image compress karein\n"
        f"🖼️ /imgconvert - Image format badlein\n"
        f"🔒 /imglock - Image lock karein\n"
        f"📂 /extractimg - PDF se images nikalye\n"
        f"🗑️ /removepage - PDF se page delete karein\n"
        f"📝 /text2pdf - Text ko PDF banayein"
        f"</blockquote>\n\n"
        
        f"<b>👑 Owner Commands:</b>\n"
        f"<blockquote>"
        f"📢 /broadcast - Auth Users ko message\n"
        f"🌍 /broadcastall - Sabhi users ko message\n"
        f"👥 /authusers - Authorized users ki list\n"
        f"✅ /auth - Access dein\n"
        f"❌ /deauth - Access hatayein\n"
        f"📊 /broadcast_history - Pichle broadcasts ki history"
        f"</blockquote>"
    )
    await context.bot.send_message(update.effective_chat.id, text, parse_mode=ParseMode.HTML)

@require_auth
async def layout_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    keyboard = [
        [ptb_btn("4-in-1 (A4 Print - Best)", "set_layout:4in1", EMOJI_PDF, "📄")],
        [
            ptb_btn("2-in-1 (Badi Slides)", "set_layout:2in1", EMOJI_PDF, "📑"),
            ptb_btn("6-in-1 (Chhoti Slides)", "set_layout:6in1", EMOJI_PDF, "📋"),
        ]
    ]
    current = user_preferences.get(update.effective_user.id, "4in1")
    text = (
        f"{em(EMOJI_SETTINGS, '⚙️')} <b>LAYOUT SELECTION</b> {em(EMOJI_SETTINGS, '⚙️')}\n\n"
        f"<blockquote>{em(EMOJI_INFO, '📌')} Aapka current layout: <b>{current}</b></blockquote>"
    )
    await context.bot.send_message(update.effective_chat.id, text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.HTML)

@require_auth
async def profile_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_data = await auth.get_user_data(user.id)
    if not user_data:
        return await update.message.reply_text("❌ Data nahi mila. Kripya /start dabayein.")
        
    expiry = user_data.get("expiry_date")
    expiry_str = expiry.strftime("%d-%m-%Y") if expiry else "Lifetime"
    ref_count = await auth.get_referral_count(user.id)
    ref_link = f"https://t.me/{(await context.bot.get_me()).username}?start=ref_{user.id}"
    
    text = (
        f"👤 <b>YOUR PROFILE</b>\n\n"
        f"<blockquote><b>Name:</b> {user.first_name}\n"
        f"<b>Username:</b> @{user.username if user.username else 'N/A'}\n"
        f"<b>ID:</b> <code>{user.id}</code>\n"
        f"<b>Status:</b> {'Premium' if await auth.is_authorized(user.id) else 'Free'}\n"
        f"<b>Expiry:</b> {expiry_str}</blockquote>\n\n"
        f"🎁 <b>Referral Link:</b>\n"
        f"<blockquote>Invite: <b>{ref_count}</b> Users\n<code>{ref_link}</code></blockquote>"
    )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)

# ==========================================
# CALLBACK HANDLER
# ==========================================
@require_auth
async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    
    if query.data == "check_join":
        await query.answer("Checking...")
        is_joined = await check_channel_membership(context.bot, query.from_user.id)
        if is_joined:
            await query.message.delete()
            await animated_start_command(update, context)
        else:
            await query.answer("❌ Channel join nahi kiya!", show_alert=True)
        return

    # 🔥 NAYE CALLBACKS
    if query.data.startswith("dl_"):
        return await download_callback(update, context)
    if query.data.startswith("copy_ref_") or query.data == "show_wallet":
        return await refer_callback(update, context)
    if query.data == "show_refer":
        return await refer_command(update, context)

    if query.data.startswith("bc_"):
        return await broadcast.broadcast_callback(update, context)
    if query.data in ["do_merge", "cancel_merge"]:
        return await merge_callback(update, context)
    if query.data in ["do_topdf", "cancel_topdf"]:
        return await topdf_callback(update, context)
    if query.data.startswith("lang_"):
        return await lang_callback(update, context)
    if query.data.startswith("office:"):
        return await office_callback(update, context)
    if query.data.startswith("convert_to:"):
        return await format_callback(update, context)

    if query.data == "show_layout":
        await query.answer()
        await query.message.delete()
        await layout_command(update, context)
    elif query.data == "show_help":
        await query.answer()
        await query.message.delete()
        await help_command(update, context)
    elif query.data == "show_plans_info":
        await query.answer("Loading Plans...", show_alert=False)
        await plan_command(update, context) 
    elif query.data.startswith("set_layout:"):
        await query.answer("Layout updated!")
        layout = query.data.split(":", 1)[1]
        user_preferences[query.from_user.id] = layout
        await query.edit_message_text(
            f"{em(EMOJI_CHECK, '✅')} <b>Layout Update Ho Gaya!</b>\n\n"
            f"<blockquote>Aapki PDFs ab <b>{layout}</b> format me convert hongi.</blockquote>",
            parse_mode=ParseMode.HTML
        )

# ==========================================
# DOCUMENT & PHOTO HANDLERS
# ==========================================
@require_auth
async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    doc = update.message.document
    if not doc: return
    
    if context.user_data.get("office_mode"):
        return await process_office_doc(update, context, doc)
    if context.user_data.get("waiting_for_extract_img"):
        context.user_data["waiting_for_extract_img"] = False
        return await process_extract_images(update, context, doc)
    if context.user_data.get("waiting_for_remove_page"):
        context.user_data["waiting_for_remove_page"] = False
        return await process_remove_page_pdf(update, context, doc)

    context.user_data["last_pdf"] = doc
    file_size_mb = (doc.file_size or 0) / (1024 * 1024)
    
    if file_size_mb > MAX_FILE_SIZE_MB:
        return await update.message.reply_text(f"{em(EMOJI_WARNING, '⚠️')} File {MAX_FILE_SIZE_MB}MB se badi hai!", parse_mode=ParseMode.HTML)

    if context.user_data.get("expecting_html"):
        context.user_data["expecting_html"] = False
        if file_size_mb > 20:
            return await update.message.reply_text(f"{em(EMOJI_WARNING, '⚠️')} File 20MB se badi hai!", parse_mode=ParseMode.HTML)
        if doc.file_name.lower().endswith(".pdf"): return await process_pdf_to_html(update, context, doc, TEMP_DIR, update.effective_user.id)
        else: return await update.message.reply_text(f"{em(EMOJI_WARNING, '⚠️')} PDF bhejein!", parse_mode=ParseMode.HTML)

    if context.user_data.get("merge_mode"):
        if file_size_mb > 20:
            return await update.message.reply_text(f"{em(EMOJI_WARNING, '⚠️')} File 20MB se badi hai!", parse_mode=ParseMode.HTML)
        if doc.file_name.lower().endswith(".pdf"): return await handle_merge_docs(update, context, doc)
        else: return await update.message.reply_text(f"{em(EMOJI_WARNING, '⚠️')} PDF bhejein!", parse_mode=ParseMode.HTML)
            
    if context.user_data.get("split_mode"):
        context.user_data["split_mode"] = False
        if file_size_mb > 20:
            return await update.message.reply_text(f"{em(EMOJI_WARNING, '⚠️')} File 20MB se badi hai!", parse_mode=ParseMode.HTML)
        if doc.file_name.lower().endswith(".pdf"): return await process_pdf_split(update, context, doc, TEMP_DIR)
        else: return await update.message.reply_text(f"{em(EMOJI_WARNING, '⚠️')} PDF bhejein!", parse_mode=ParseMode.HTML)
            
    if context.user_data.get("expecting_img"):
        context.user_data["expecting_img"] = False
        if file_size_mb > 20:
            return await update.message.reply_text(f"{em(EMOJI_WARNING, '⚠️')} File 20MB se badi hai!", parse_mode=ParseMode.HTML)
        if doc.file_name.lower().endswith(".pdf"): return await process_pdf_to_zip(update, context, doc, TEMP_DIR, update.effective_user.id)
        else: return await update.message.reply_text(f"{em(EMOJI_WARNING, '⚠️')} PDF bhejein!", parse_mode=ParseMode.HTML)

    file_name = doc.file_name or "document.pdf"
    if not file_name.lower().endswith(".pdf"):
        return await update.message.reply_text(f"{em(EMOJI_WARNING, '⚠️')} Sirf PDF bhejiye.", parse_mode=ParseMode.HTML)
        
    user_id = update.effective_user.id
    selected_layout = user_preferences.get(user_id, "4in1")
    
    status_msg = await update.message.reply_text(f"{em(EMOJI_DOWNLOAD, '📥')} <b>Downloading...</b>", parse_mode=ParseMode.HTML)
    
    input_path = TEMP_DIR / f"{user_id}_{doc.file_id}.pdf"
    output_filename = f"{Path(file_name).stem}_{selected_layout}.pdf"
    output_path = TEMP_DIR / f"{user_id}_{doc.file_id}_{selected_layout}.pdf"
    
    try:
        mtproto = None
        if file_size_mb > 20:
            mtproto = await get_mtproto_client()
            tg_msg = await fetch_mtproto_message(mtproto, update.effective_chat.id, update.message.message_id)
            await mtproto.download_media(tg_msg, file=str(input_path))
        else:
            tg_file = await context.bot.get_file(doc.file_id)
            await tg_file.download_to_drive(custom_path=str(input_path))
        src_pdf = fitz.open(str(input_path))
        orig_pages = len(src_pdf)
        src_pdf.close()
        
        await status_msg.edit_text(f"{em(EMOJI_SETTINGS, '⚙️')} <b>Converting...</b>", parse_mode=ParseMode.HTML)
        
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, convert_pdf_to_4in1, str(input_path), str(output_path), selected_layout)
        
        out_pdf = fitz.open(str(output_path))
        out_pages = len(out_pdf)
        out_pdf.close()
        
        caption = f"{em(EMOJI_CHECK, '✅')} <b>Successful!</b>\n<blockquote>{em(EMOJI_PDF, '📄')} Original: {orig_pages}\n{em(EMOJI_FILE, '📑')} New: {out_pages}</blockquote>"
        out_size_mb = output_path.stat().st_size / (1024 * 1024)
        if out_size_mb > 50:
            from telethon.tl.types import DocumentAttributeFilename
            if mtproto is None:
                mtproto = await get_mtproto_client()
                await fetch_mtproto_message(mtproto, update.effective_chat.id, update.message.message_id)
            await status_msg.edit_text(f"{em(EMOJI_UPLOAD, '📤')} <b>Uploading...</b>", parse_mode=ParseMode.HTML)
            input_file = await mtproto.upload_file(str(output_path), file_name=output_filename, part_size_kb=512)
            await mtproto.send_file(
                update.effective_chat.id,
                file=input_file,
                caption=caption,
                parse_mode="html",
                reply_to=update.message.message_id,
                force_document=True,
                attributes=[DocumentAttributeFilename(output_filename)],
            )
        else:
            with open(output_path, "rb") as f_out:
                await update.message.reply_document(
                    document=f_out, filename=output_filename, 
                    caption=caption,
                    parse_mode=ParseMode.HTML
                )
        await status_msg.delete()
    except Exception as e:
        try:
            await status_msg.edit_text(f"{em(EMOJI_CROSS, '❌')} <b>Failed:</b> <code>{str(e)}</code>", parse_mode=ParseMode.HTML)
        except Exception:
            pass
    finally:
        if input_path.exists(): input_path.unlink()
        if output_path.exists(): output_path.unlink()

@require_auth
async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    photo = update.message.photo[-1]
    if context.user_data.get("topdf_mode"): await handle_topdf_photos(update, context, photo)
    elif context.user_data.get("waiting_for_img_convert"):
        context.user_data["waiting_for_img_convert"] = False
        await process_img_convert(update, context, photo)
    elif context.user_data.get("waiting_for_compress"):
        context.user_data["waiting_for_compress"] = False
        await process_compress(update, context, photo)
    elif context.user_data.get("waiting_for_ocr"):
        context.user_data["waiting_for_ocr"] = False
        await process_ocr(update, context, photo)
    elif context.user_data.get("waiting_for_img_lock"):
        context.user_data["waiting_for_img_lock"] = False
        await process_img_lock(update, context, photo)
    else:
        await update.message.reply_text(f"{em(EMOJI_WARNING, '⚠️')} Galat Input!", parse_mode=ParseMode.HTML)

@require_auth
async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # 🔥 SABSE PEHLE MEDIA LINK CHECK KARO
    if await handle_media_link(update, context):
        return

    if await handle_feedback_text(update, context): return
    
    if context.user_data.get("waiting_for_link2pdf"):
        context.user_data["waiting_for_link2pdf"] = False
        return await process_link2pdf(update, context, update.message.text)
    if context.user_data.get("waiting_for_text2pdf"):
        context.user_data["waiting_for_text2pdf"] = False
        return await process_text2pdf(update, context, update.message.text)
    if context.user_data.get("waiting_for_img_lock_pwd"):
        context.user_data["waiting_for_img_lock_pwd"] = False
        return await process_img_lock_pwd(update, context, update.message.text)
    if context.user_data.get("waiting_for_remove_page_num"):
        context.user_data["waiting_for_remove_page_num"] = False
        return await process_remove_page_num(update, context, update.message.text)
        
    if context.user_data.get("waiting_for_lock_pwd"):
        context.user_data["waiting_for_lock_pwd"] = False
        return await process_pdf_lock(update, context, context.user_data["last_pdf"], TEMP_DIR, update.message.text)
    if context.user_data.get("waiting_for_unlock_pwd"):
        context.user_data["waiting_for_unlock_pwd"] = False
        return await process_pdf_unlock(update, context, context.user_data["last_pdf"], TEMP_DIR, update.message.text)
    if context.user_data.get("waiting_for_watermark"):
        context.user_data["waiting_for_watermark"] = False
        return await process_pdf_watermark(update, context, context.user_data["last_pdf"], TEMP_DIR, update.message.text)

# ==========================================
# MODE SETTER COMMANDS
# ==========================================
@require_auth
async def set_merge_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear() 
    await merge_command(update, context)
@require_auth
async def set_split_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear() 
    await split_command(update, context)
@require_auth
async def set_topdf_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear() 
    await topdf_command(update, context)
@require_auth
async def set_img_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear() 
    context.user_data["expecting_img"] = True
    await img_command(update, context)
@require_auth
async def set_html_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear() 
    context.user_data["expecting_html"] = True
    await html_command(update, context)

# ==========================================
# OWNER COMMANDS
# ==========================================
async def auth_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not auth.is_owner(update.effective_user.id): return await update.message.reply_text(get_owner_only_msg(), parse_mode=ParseMode.HTML)
    if not context.args: return await update.message.reply_text(f"{em(EMOJI_WARNING, '⚠️')} Format: <code>/auth 123456789 30</code>", parse_mode=ParseMode.HTML)
    try:
        target_id = int(context.args[0])
        days = int(context.args[1]) if len(context.args) > 1 else 0
        try:
            user = await context.bot.get_chat(target_id)
            name, username = user.first_name, user.username or "N/A"
        except:
            name, username = "Unknown", "N/A"
        await auth.add_user(target_id, name, username, days)
        await update.message.reply_text(get_auth_success_msg(target_id, days), parse_mode=ParseMode.HTML)
    except ValueError:
        await update.message.reply_text(f"{em(EMOJI_WARNING, '⚠️')} Invalid ID/Days!", parse_mode=ParseMode.HTML)

async def deauth_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not auth.is_owner(update.effective_user.id): return await update.message.reply_text(get_owner_only_msg(), parse_mode=ParseMode.HTML)
    if not context.args: return await update.message.reply_text(f"{em(EMOJI_WARNING, '⚠️')} Format: <code>/deauth 123456789</code>", parse_mode=ParseMode.HTML)
    try:
        target_id = int(context.args[0])
        if target_id == auth.owner_id:
            return await update.message.reply_text(f"{em(EMOJI_WARNING, '⚠️')} <b>Aap khud ko (Owner) deauth nahi kar sakte!</b>", parse_mode=ParseMode.HTML)
        await auth.remove_user(target_id)
        await update.message.reply_text(get_deauth_success_msg(target_id), parse_mode=ParseMode.HTML)
    except ValueError:
        await update.message.reply_text(f"{em(EMOJI_WARNING, '⚠️')} Invalid ID!", parse_mode=ParseMode.HTML)

async def get_id_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"{em(EMOJI_USER, '🆔')} <b>ID:</b> <code>{update.effective_user.id}</code>", parse_mode=ParseMode.HTML)

# ==========================================
# BOT MENU SETUP
# ==========================================
async def post_init(application):
    commands = [
        BotCommand("start", "🚀 बॉट को शुरू करें"),
        BotCommand("plan", "💎 प्रीमियम प्लान्स"),
        BotCommand("profile", "👤 मेरी प्रोफाइल देखें"),
        BotCommand("refer", "🎁 रेफर और अर्न करें"),
        BotCommand("layout", "🎛️ लेआउट बदलें"),
        BotCommand("img", "🖼️ PDF से फोटो बनाएं"),
        BotCommand("merge", "🔗 PDFs को जोड़ें"),
        BotCommand("split", "✂️ PDF को तोड़ें"),
        BotCommand("topdf", "📄 फोटो से PDF बनाएं"),
        BotCommand("help", "📖 मदद और सभी कमांड्स"),
        BotCommand("id", "🆔 अपनी आईडी देखें"),
        BotCommand("broadcast", "📢 Auth Users को मैसेज (Owner)"),
        BotCommand("broadcastall", "🌍 सभी को मैसेज (Owner)"),
        BotCommand("authusers", "👥 यूज़र्स की लिस्ट (Owner)"),
        BotCommand("auth", "✅ एक्सेस दें (Owner)"),
        BotCommand("deauth", "❌ एक्सेस हटाएं (Owner)"),
    ]
    await application.bot.set_my_commands(commands)

def main():
    if not BOT_TOKEN: sys.exit(1)
    app = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .connect_timeout(30)
        .read_timeout(120)
        .write_timeout(120)
        .pool_timeout(30)
        .post_init(post_init)
        .build()
    )
    
    app.add_handler(CommandHandler("start", animated_start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("plan", plan_command))
    app.add_handler(CommandHandler("profile", profile_command))
    app.add_handler(CommandHandler("refer", refer_command)) # 🔥 Naya Command
    app.add_handler(CommandHandler("layout", layout_command))
    app.add_handler(CommandHandler("id", get_id_command))
    
    app.add_handler(CommandHandler("img", set_img_mode))
    app.add_handler(CommandHandler("merge", set_merge_mode))
    app.add_handler(CommandHandler("split", set_split_mode))
    app.add_handler(CommandHandler("topdf", set_topdf_mode))
    app.add_handler(CommandHandler("html", set_html_mode))
    
    app.add_handler(CommandHandler("ocr", ocr_command))
    app.add_handler(CommandHandler("link2pdf", link2pdf_command))
    app.add_handler(CommandHandler("office", office_convert_command))
    app.add_handler(CommandHandler("compress", compress_command))
    app.add_handler(CommandHandler("imgconvert", img_convert_command))
    app.add_handler(CommandHandler("imglock", img_lock_command))
    app.add_handler(CommandHandler("extractimg", extract_images_command))
    app.add_handler(CommandHandler("removepage", remove_page_command))
    app.add_handler(CommandHandler("text2pdf", text2pdf_command))
    
    app.add_handler(CommandHandler("privacy", privacy_command))
    app.add_handler(CommandHandler("lock", lock_command))
    app.add_handler(CommandHandler("unlock", unlock_command))
    app.add_handler(CommandHandler("watermark", watermark_command))
    app.add_handler(CommandHandler("set_lang", set_lang_command))
    app.add_handler(CommandHandler("feedback", feedback_command))
    
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    
    app.add_handler(CommandHandler("auth", auth_command))
    app.add_handler(CommandHandler("deauth", deauth_command))
    app.add_handler(CommandHandler("broadcast", broadcast.broadcast_command))
    app.add_handler(CommandHandler("broadcastall", broadcast.broadcast_all_command))
    app.add_handler(CommandHandler("authusers", broadcast.authusers_command))
    app.add_handler(CommandHandler("broadcast_history", broadcast.broadcast_history_command))
    
    app.run_polling()

if __name__ == "__main__":
    main()
