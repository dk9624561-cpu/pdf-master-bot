FROM python:3.11-slim

# Prevent interactive prompts during apt install
ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1
ENV XDG_CONFIG_HOME=/tmp/.config
ENV XDG_CACHE_HOME=/tmp/.cache

# Install Chromium + runtime deps, Hindi/Devanagari fonts (HTML-to-PDF), Tesseract (OCR), and ffmpeg (media downloader)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    chromium \
    dbus \
    fonts-noto-core \
    fonts-deva \
    fonts-noto-cjk \
    fonts-freefont-ttf \
    tesseract-ocr \
    tesseract-ocr-hin \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Point Chromium environment variable for converter.py
ENV CHROME_BIN=/usr/bin/chromium

WORKDIR /app

# Copy dependency requirements first for fast caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application files and ensure temp/cache dirs exist
COPY . .
RUN mkdir -p /app/temp_files /tmp/.config /tmp/.cache

# Run bot
CMD ["python", "-u", "bot.py"]
