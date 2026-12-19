"""Tugas laporan mingguan untuk Vercel Schedules."""

from datetime import datetime, timedelta

from api.index import (
    TELEGRAM_CHAT_ID, NOTION_DATA_SOURCE_ID, WAKTU_WIB, awal_minggu, cari_baris,
    kirim_telegram, laporan, notion_request,
)

async def weekly():
    if not TELEGRAM_CHAT_ID:
        raise RuntimeError("Chat Telegram belum diatur")
    awal = awal_minggu(datetime.now(WAKTU_WIB).date()) - timedelta(days=7)
    identitas = f"laporan:mingguan:{awal.isoformat()}"
    sudah = await cari_baris({"property": "Pesan ID", "rich_text": {"equals": identitas}})
    if sudah:
        return {"ok": True, "status": "sudah_terkirim"}
    teks = await laporan("minggu_lalu")
    ids = await kirim_telegram(TELEGRAM_CHAT_ID, teks)
    await notion_request("pages", {
        "parent": {"data_source_id": NOTION_DATA_SOURCE_ID},
        "properties": {
            "Nama": {"title": [{"text": {"content": f"Laporan mingguan {awal}"}}]},
            "Tanggal": {"date": {"start": awal.isoformat()}},
            "Kategori": {"rich_text": [{"text": {"content": "Laporan / Terkirim"}}]},
            "Nominal": {"number": 0},
            "Pesan ID": {"rich_text": [{"text": {"content": identitas}}]},
        },
    })
    return {"ok": True, "status": "terkirim", "message_ids": ids}
