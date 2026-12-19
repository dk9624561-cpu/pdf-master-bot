# PDF Master Bot (4-in-1 + PDF Tools)

A Telegram bot built with `python-telegram-bot` and **Telethon (MTProto)** for converting slide PDFs into printable multi-slide layouts (4-in-1, 2-in-1, 6-in-1) — with **up to 2 GB (2000 MB)** file support — plus a suite of PDF, image, and utility tools.

## Features

- **4-in-1 / 2-in-1 / 6-in-1 Converter:** Preserves aspect ratio and vector quality on A4 sheets.
- **Large File Support (50 MB+ up to 2 GB):** Uses standard Bot API for small files and automatically switches to Telethon MTProto (`receive_updates=False`, 512 KB upload chunks) for files > 20 MB download / > 50 MB upload.
- **PDF Tools:** `/img`, `/merge`, `/split`, `/topdf`, `/html`, `/lock`, `/unlock`, `/watermark`, `/extractimg`, `/removepage`, `/office`, `/link2pdf`, `/text2pdf`.
- **Image & Media Tools:** `/ocr`, `/compress`, `/imgconvert`, `/imglock`, plus automatic media link detection (`yt-dlp`).
- **Admin & User System:** `/auth`, `/deauth`, `/authusers`, `/broadcast`, `/broadcastall`, `/broadcast_history`, `/profile`, `/refer`, `/plan`, `/feedback`.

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
