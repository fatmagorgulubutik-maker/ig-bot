import os
import asyncio
import re
import tempfile
from pathlib import Path

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters, CallbackQueryHandler
import yt_dlp

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")

IG_REGEX = re.compile(r"(https?://(?:www\.)?instagram\.com/(?:p|reel|reels|tv)/[A-Za-z0-9_\-]+)")

def download_instagram(url: str, output_path: Path):
    ydl_opts = {
        'outtmpl': str(output_path / '%(id)s.%(ext)s'),
        'format': 'best[ext=mp4]/best',
        'quiet': True,
        'no_warnings': True,
        'extract_flat': False,
        'writethumbnail': False,
        'writeinfojson': False,
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        filename = ydl.prepare_filename(info)
        return Path(filename), info

def get_caption(info: dict) -> str:
    """yt-dlp info dict'inden açıklama çek"""
    uploader = info.get('uploader') or info.get('channel') or info.get('uploader_id') or 'bilinmiyor'

    # Açıklama için birden fazla alanı dene
    description = (
        info.get('description') or
        info.get('title') or
        ''
    ).strip()

    # UTF-8 fix: bozuk karakterleri temizle
    description = description.encode('utf-8', errors='ignore').decode('utf-8')
    uploader = uploader.encode('utf-8', errors='ignore').decode('utf-8')

    if description:
        caption = f"👤 @{uploader}\n\n{description}"
    else:
        caption = f"👤 @{uploader}"

    return caption[:1024] # Telegram limiti

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("📸 Gönderi/Reels İndir", callback_data="mode_post")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        "Selam! 👋 Instagram gönderi veya reels linki at.\n\n"
        "✅ Çalışan: Gönderi, Reels, Carousel\n"
        "❌ Çalışmayan: Hikaye, Öne çıkan, Gizli hesap\n\n"
        "Login yok, public içerikler iner.",
        reply_markup=reply_markup,
        disable_web_page_preview=True
    )

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("Gönderi veya Reels linkini at:\nhttps://instagram.com/p/xxxxx\nhttps://instagram.com/reel/xxxxx")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    if not text:
        return

    urls = IG_REGEX.findall(text)
    if not urls:
        await update.message.reply_text("Instagram gönderi veya reels linki atman lazım.")
        return

    url = urls[0]
    processing_msg = await update.message.reply_text("⏳ İndiriliyor...")

    temp_dir = None
    try:
        temp_dir = Path(tempfile.mkdtemp(prefix="ig_yt_"))
        file_path, info = await asyncio.to_thread(download_instagram, url, temp_dir)

        if not file_path.exists():
            await processing_msg.edit_text("❌ Dosya indirilemedi. Link private olabilir veya Instagram engelledi.")
            return

        caption = get_caption(info)

        if file_path.suffix.lower() in ['.mp4', '.mkv', '.webm', '.mov']:
            await update.message.reply_video(
                video=open(file_path, "rb"),
                caption=caption,
                supports_streaming=True
            )
        elif file_path.suffix.lower() in ['.jpg', '.jpeg', '.png', '.webp']:
            await update.message.reply_photo(
                photo=open(file_path, "rb"),
                caption=caption
            )
        else:
            await update.message.reply_document(
                document=open(file_path, "rb"),
                caption=caption
            )

        await processing_msg.delete()

    except yt_dlp.utils.DownloadError as e:
        err_str = str(e).lower()
        if "private" in err_str or "login" in err_str:
            await processing_msg.edit_text("🔒 Bu içerik gizli veya login istiyor.")
        elif "not available" in err_str or "not found" in err_str:
            await processing_msg.edit_text("❌ Gönderi bulunamadı veya silinmiş.")
        else:
            await processing_msg.edit_text(f"⚠️ İndirme hatası: {str(e)[:150]}")
    except Exception as e:
        await processing_msg.edit_text(f"Hata: {str(e)[:200]}")
    finally:
        if temp_dir and temp_dir.exists():
            for file in temp_dir.iterdir():
                try: file.unlink()
                except: pass
            try: temp_dir.rmdir()
            except: pass

def main():
    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button_handler, pattern="^mode_"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    print("Bot çalışıyor...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()