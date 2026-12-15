import os

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from google import genai

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
TELEGRAM_API_URL = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"

app = FastAPI()


def tanya_ai(prompt: str) -> str:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY belum diatur")

    client = genai.Client(api_key=GEMINI_API_KEY)
    result = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
    )
    return result.text or "Maaf, AI tidak menghasilkan jawaban teks."


@app.post("/webhook")
async def webhook(
    update: dict,
    secret_token: str | None = Header(None, alias="X-Telegram-Bot-Api-Secret-Token"),
):
    if secret_token != os.getenv("TELEGRAM_WEBHOOK_SECRET"):
        raise HTTPException(status_code=403, detail="Forbidden")

    message = update.get("message") or {}
    text = message.get("text")
    chat_id = (message.get("chat") or {}).get("id")

    if text is None or chat_id is None:
        return {"ok": True, "status": "ignored"}

    if not TELEGRAM_CHAT_ID or str(chat_id) != TELEGRAM_CHAT_ID:
        return {"ok": True, "status": "ignored"}

    try:
        answer = tanya_ai(text)
    except Exception as error:
        answer = f"Terjadi kesalahan saat meminta jawaban AI: {error}"

    async with httpx.AsyncClient(timeout=10.0) as client:
        for start in range(0, len(answer), 4000):
            response = await client.post(
                TELEGRAM_API_URL,
                json={"chat_id": chat_id, "text": answer[start : start + 4000]},
            )
            if response.status_code != 200:
                raise HTTPException(
                    status_code=502,
                    detail=f"Telegram API mengembalikan status {response.status_code}",
                )

    return {"ok": True, "status": "sent"}
