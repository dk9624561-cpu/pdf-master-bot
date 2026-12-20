# PDF Master Bot (4-in-1 + PDF Tools)

A Telegram bot built with `python-telegram-bot` and **Telethon (MTProto)** for converting slide PDFs into printable multi-slide layouts (4-in-1, 2-in-1, 6-in-1) — with **up to 2 GB (2000 MB)** file support — plus a suite of PDF, image, and utility tools.

## Features

- **4-in-1 / 2-in-1 / 6-in-1 Converter:** Preserves aspect ratio and vector quality on A4 sheets.
- **Large File Support (20 MB / 50 MB+ up to 2 GB):** Uses `hariom/tg_files.py` with automatic Telethon MTProto switching (512 KB chunks), extended media upload timeouts (600s), and live `%` download/upload progress bars across all commands.
- **HTML Summary → 1–2 Page A4 PDF (`/html2pdf` or direct `.html`/`.htm` upload):** Compact 2-column print-ready layout with Hindi Devanagari typography, topic badges, and timestamps (`converter.py`, plus local CLI `convert_local.py`).
- **Target-Size Compressor (`/compress`):** Presets (`100 KB`–`50 MB`), custom KB/MB size limit, `Auto` mode, and `Last PDF` shortcut for both PDFs and images.
- **PDF Tools:** `/img`, `/merge`, `/split`, `/topdf`, `/html`, `/html2pdf`, `/lock`, `/unlock`, `/watermark`, `/extractimg`, `/removepage`, `/office`, `/link2pdf`, `/text2pdf`.
- **Image & Media Tools:** `/ocr`, `/compress`, `/imgconvert`, `/imglock`, plus automatic media link detection (`yt-dlp`).
- **Admin & User System:** `/auth`, `/deauth`, `/authusers`, `/broadcast`, `/broadcastall`, `/broadcast_history`, `/profile`, `/refer`, `/plan`, `/feedback`.

## Cloud Deploy (Railway / Docker)

The repo includes `Dockerfile`, `railway.json`, and `.dockerignore` pre-configured with Chromium (`CHROME_BIN=/usr/bin/chromium`), Devanagari fonts (`fonts-noto-core`, `fonts-deva`), Tesseract OCR (`tesseract-ocr-hin`), and `ffmpeg`.
Set `BOT_TOKEN`, `API_ID`, `API_HASH`, `OWNER_ID`, and `ADMIN_ID` in your platform's environment variables.

## Setup

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in your credentials:
   ```bash
   cp .env.example .env
   ```
   - `BOT_TOKEN`: from [@BotFather](https://t.me/BotFather)
   - `API_ID` & `API_HASH`: from [my.telegram.org](https://my.telegram.org) (required for files > 20 MB / 50 MB)
   - `OWNER_ID` / `ADMIN_ID`: your Telegram user ID
3. Run the bot:
   ```bash
   python bot.py
   ```

## CLI Converter

You can also convert PDFs locally without Telegram:
```bash
python pdf_converter.py slides.pdf -l 4in1
```
Supported layouts: `4in1`, `2in1`, `6in1`.
