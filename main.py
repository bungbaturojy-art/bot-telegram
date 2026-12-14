import asyncio
import os

from dotenv import load_dotenv
from google import genai
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import Application, ContextTypes, MessageHandler, filters

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")


def tanya_ai(prompt):
    if not GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY belum diatur")

    client = genai.Client(api_key=GEMINI_API_KEY)
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
    )
    return response.text or "Maaf, AI tidak menghasilkan jawaban teks."


async def tangani_pesan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return

    chat_id_diizinkan = os.getenv("TELEGRAM_CHAT_ID")
    if not chat_id_diizinkan or str(update.effective_chat.id) != chat_id_diizinkan:
        return

    await update.effective_chat.send_action(ChatAction.TYPING)
    try:
        jawaban = await asyncio.to_thread(tanya_ai, update.message.text)
    except Exception as error:
        await update.message.reply_text(f"Terjadi kesalahan saat meminta jawaban AI: {error}")
        return

    for awal in range(0, len(jawaban), 4000):
        await update.message.reply_text(jawaban[awal : awal + 4000])


def main():
    if not TELEGRAM_TOKEN:
        raise ValueError("TELEGRAM_TOKEN belum diatur")

    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, tangani_pesan))
    app.run_polling()


if __name__ == "__main__":
    main()
