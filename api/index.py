import os
import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from google import genai
from google.genai import types
from pydantic import BaseModel, Field
from finance import awal_minggu, bulan_sebelumnya, hitung, kelompok, periode_bulan, usulan_anggaran

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
NOTION_TOKEN = os.getenv("NOTION_TOKEN")
NOTION_DATA_SOURCE_ID = os.getenv("NOTION_DATA_SOURCE_ID")
TELEGRAM_API_URL = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
WAKTU_WIB = timezone(timedelta(hours=7))

app = FastAPI()


async def notion_request(path: str, payload: dict | None = None, method: str = "POST") -> dict:
    if not NOTION_TOKEN or not NOTION_DATA_SOURCE_ID:
        raise RuntimeError("Konfigurasi Notion belum diatur")
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.request(
            method,
            f"https://api.notion.com/v1/{path}",
            headers={"Authorization": f"Bearer {NOTION_TOKEN}", "Notion-Version": "2025-09-03"},
            json=payload,
        )
        response.raise_for_status()
        return response.json()


async def cari_baris(filter_: dict | None = None) -> list[dict]:
    rows = []
    cursor = None
    while True:
        payload = {"page_size": 100}
        if filter_:
            payload["filter"] = filter_
        if cursor:
            payload["start_cursor"] = cursor
        result = await notion_request(f"data_sources/{NOTION_DATA_SOURCE_ID}/query", payload)
        rows.extend(result.get("results", []))
        cursor = result.get("next_cursor")
        if not result.get("has_more") or not cursor:
            return rows


def teks_properti(props: dict, nama: str) -> str:
    return "".join(t.get("plain_text", "") for t in props.get(nama, {}).get("rich_text", []))


async def transaksi_periode(awal, akhir) -> list[dict]:
    rows = await cari_baris({"and": [
        {"property": "Tanggal", "date": {"on_or_after": awal.isoformat()}},
        {"property": "Tanggal", "date": {"before": akhir.isoformat()}},
    ]})
    hasil = []
    for row in rows:
        props = row["properties"]
        hasil.append({
            "kategori": teks_properti(props, "Kategori"),
            "jenis": (props.get("Jenis", {}).get("select") or {}).get("name"),
            "nominal": int(props.get("Nominal", {}).get("number") or 0),
        })
    return hasil


async def laporan(periode: str = "bulan") -> str:
    hari = datetime.now(WAKTU_WIB).date()
    if len(periode) == 7 and periode[4:5] == "-":
        tanggal = datetime.strptime(periode, "%Y-%m").date()
        awal, akhir = periode_bulan(tanggal)
        label = awal.strftime("%m/%Y")
    elif periode == "bulan_lalu":
        awal, akhir = bulan_sebelumnya(hari, 1)[0]
        label = awal.strftime("%m/%Y")
    elif periode == "bulan":
        awal, akhir = periode_bulan(hari)
        label = awal.strftime("%m/%Y")
    else:
        awal = awal_minggu(hari)
        if periode == "minggu_lalu":
            awal -= timedelta(days=7)
        akhir = awal + timedelta(days=7)
        label = f"{awal:%d/%m} – {(akhir - timedelta(days=1)):%d/%m/%Y}"
    data = hitung(await transaksi_periode(awal, akhir))
    dana = await baca_dana()
    target = dana["pokok_bulanan"] * 6
    progres = min(100, max(0, dana["dana_aman"] * 100 // target)) if target else 0
    bar = "█" * (progres // 10) + "░" * (10 - progres // 10)
    baris = [
        f"LAPORAN KEUANGAN {label}",
        f"Pemasukan {rupiah(data['pemasukan'])}",
        f"Pengeluaran {rupiah(data['pengeluaran'])}",
        f"Selisih {rupiah(data['pemasukan'] - data['pengeluaran'])}",
        f"Pokok {rupiah(data['Pokok'])}",
        f"Jajan {rupiah(data['Jajan'])}",
        f"Lainnya {rupiah(data['Lainnya'])}",
        f"Dana aman {bar} {progres}%" if target else "Target dana aman belum diatur.",
        f"{rupiah(dana['dana_aman'])} / {rupiah(target)}" if target else "",
        f"Tabungan {rupiah(dana['tabungan'])}",
    ]
    terbesar = sorted(data["kategori"].items(), key=lambda x: x[1], reverse=True)[:3]
    if terbesar:
        baris.append("Kategori terbesar\n" + "\n".join(f"{k} {rupiah(v)}" for k, v in terbesar))
    if data["pemasukan"] < data["pengeluaran"]:
        saran = "Pengeluaran melampaui pemasukan tercatat. Tinjau pengeluaran yang dapat ditunda."
    elif target and dana["dana_aman"] < target:
        saran = f"Dana aman masih kurang {rupiah(target - dana['dana_aman'])}. Sisihkan sesuai kemampuan."
    else:
        saran = "Tinjau pengeluaran dan lanjutkan tabungan sesuai tujuanmu."
    baris.append("Saran\n" + saran)
    return "\n\n".join(b for b in baris if b)


@dataclass
class Usulan:
    teks: str
    tindakan: list[str]


async def simpan_usulan(usulan: Usulan, chat_id: int, message_id: int) -> None:
    isi = json.dumps(usulan.tindakan, ensure_ascii=False)
    potongan = [{"type": "text", "text": {"content": isi[i:i + 1800]}}
                for i in range(0, len(isi), 1800)]
    await notion_request("pages", {
        "parent": {"data_source_id": NOTION_DATA_SOURCE_ID},
        "properties": {
            "Nama": {"title": [{"text": {"content": usulan.teks[:2000]}}]},
            "Tanggal": {"date": {"start": datetime.now(WAKTU_WIB).date().isoformat()}},
            "Kategori": {"rich_text": [{"text": {"content": "Usulan / Menunggu"}}]},
            "Nominal": {"number": 0},
            "Pesan ID": {"rich_text": [{"text": {"content": f"usulan:{chat_id}:{message_id}"}}]},
        },
        "children": [{"object": "block", "type": "paragraph",
                      "paragraph": {"rich_text": potongan}}],
    })


async def jawab_usulan(keputusan: str, chat_id: int, reply_id: int) -> str:
    rows = await cari_baris({"property": "Pesan ID", "rich_text": {
        "equals": f"usulan:{chat_id}:{reply_id}"}})
    if not rows:
        return "Pesan yang dibalas bukan usulan yang tercatat."
    row = rows[0]
    kategori = teks_properti(row["properties"], "Kategori")
    if kategori != "Usulan / Menunggu":
        return "Usulan ini sudah diselesaikan."
    page_id = row["id"]
    if keputusan == "setuju":
        blok = await notion_request(f"blocks/{page_id}/children", method="GET")
        isi = "".join(t.get("plain_text", "") for b in blok.get("results", [])
                      for t in b.get("paragraph", {}).get("rich_text", []))
        tindakan = json.loads(isi)
        for i, catatan in enumerate(tindakan):
            await catat_transaksi(catatan, f"usulan:{page_id}:{i}")
        status = "Disetujui"
    else:
        status = "Dibatalkan"
    await notion_request(f"pages/{page_id}", {
        "properties": {"Kategori": {"rich_text": [
            {"text": {"content": f"Usulan / {status}"}}
        ]}},
    }, method="PATCH")
    return f"Usulan {status.lower()}."


async def usulan_bulanan() -> str | Usulan:
    hari = datetime.now(WAKTU_WIB).date()
    bulan = [await transaksi_periode(a, b) for a, b in bulan_sebelumnya(hari)]
    hasil = usulan_anggaran(bulan)
    if not hasil["bulan"] or hasil["Pokok"] <= 0:
        return "Riwayat kebutuhan pokok belum cukup. Atur dengan /target_aman 500000."
    pokok = hasil["Pokok"]
    return Usulan(
        f"Usulan anggaran bulanan dari {hasil['bulan']} bulan dengan catatan\n"
        f"Pokok {rupiah(pokok)}\nJajan {rupiah(hasil['Jajan'])}\n"
        f"Lainnya {rupiah(hasil['Lainnya'])}\nTarget dana aman {rupiah(pokok * 6)}"
        "\nReply setuju atau batal.",
        [f"Pemasukan | Pengaturan / Pokok bulanan | {pokok} | Anggaran pokok bulanan",
         f"Pemasukan | Pengaturan / Jajan bulanan | {hasil['Jajan']} | Anggaran jajan bulanan",
         f"Pemasukan | Pengaturan / Lainnya bulanan | {hasil['Lainnya']} | Anggaran lainnya bulanan"],
    )


async def catat_transaksi(text: str, pesan_id: str) -> str:
    bagian = [bagian.strip() for bagian in text.split("|")]
    if len(bagian) != 4:
        return "Format /catat pengeluaran | kategori | nominal | keterangan"
    jenis, kategori, nominal, keterangan = bagian
    jenis = {"pengeluaran": "Pengeluaran", "pemasukan": "Pemasukan"}.get(jenis.lower())
    nominal = nominal.replace(".", "")
    if (not jenis or not kategori or not keterangan or not nominal.isdigit()
            or int(nominal) < 0 or (int(nominal) == 0 and not kategori.startswith("Pengaturan / "))):
        return "Gunakan jenis pemasukan atau pengeluaran dan nominal rupiah positif."

    existing = await notion_request(
        f"data_sources/{NOTION_DATA_SOURCE_ID}/query",
        {"filter": {"property": "Pesan ID", "rich_text": {"equals": pesan_id}}},
    )
    if existing.get("results"):
        return "Transaksi ini sudah tercatat."

    await notion_request("pages", {
        "parent": {"data_source_id": NOTION_DATA_SOURCE_ID},
        "properties": {
            "Nama": {"title": [{"text": {"content": keterangan[:2000]}}]},
            "Tanggal": {"date": {"start": datetime.now(WAKTU_WIB).date().isoformat()}},
            "Jenis": {"select": {"name": jenis}},
            "Kategori": {"rich_text": [{"text": {"content": kategori[:2000]}}]},
            "Nominal": {"number": int(nominal)},
            "Pesan ID": {"rich_text": [{"text": {"content": pesan_id}}]},
        },
    })
    return f"Tercatat {jenis.lower()} Rp{int(nominal):,} untuk {keterangan}.".replace(",", ".")


async def ringkasan_bulan(anggaran_pokok: int | None = None) -> str:
    sekarang = datetime.now(WAKTU_WIB).date()
    awal = sekarang.replace(day=1)
    akhir = (awal + timedelta(days=32)).replace(day=1)
    filter_tanggal = {"and": [
        {"property": "Tanggal", "date": {"on_or_after": awal.isoformat()}},
        {"property": "Tanggal", "date": {"before": akhir.isoformat()}},
    ]}
    pemasukan = pengeluaran = pokok = jajan = 0
    cursor = None
    while True:
        payload = {"filter": filter_tanggal}
        if cursor:
            payload["start_cursor"] = cursor
        data = await notion_request(f"data_sources/{NOTION_DATA_SOURCE_ID}/query", payload)
        for row in data.get("results", []):
            properties = row.get("properties", {})
            kategori = "".join(t.get("plain_text", "") for t in properties.get("Kategori", {}).get("rich_text", []))
            if kategori.startswith(("Pengaturan / ", "Dana aman / ", "Tabungan / ")):
                continue
            jenis = (properties.get("Jenis", {}).get("select") or {}).get("name")
            nominal = properties.get("Nominal", {}).get("number") or 0
            if jenis == "Pemasukan":
                pemasukan += nominal
            elif jenis == "Pengeluaran":
                pengeluaran += nominal
                if kategori.startswith("Pokok / "):
                    pokok += nominal
                elif kategori.startswith("Nonpokok / Jajan"):
                    jajan += nominal
        cursor = data.get("next_cursor")
        if not data.get("has_more") or not cursor:
            break
    def rupiah(nilai):
        return f"Rp{nilai:,.0f}".replace(",", ".")
    ringkasan = (f"Ringkasan {awal:%m/%Y}\nPemasukan {rupiah(pemasukan)}\n"
                 f"Pengeluaran {rupiah(pengeluaran)}\nSaldo {rupiah(pemasukan - pengeluaran)}")
    if anggaran_pokok is not None:
        ringkasan += (f"\nPokok {rupiah(pokok)}\nJajan {rupiah(jajan)}"
                      f"\nSisa anggaran pokok {rupiah(anggaran_pokok - pokok)}")
        if pokok > anggaran_pokok:
            ringkasan += "\nPengeluaran pokok melewati anggaran. Tinjau catatan dan kebutuhan bulan ini."
        elif pemasukan < pengeluaran:
            ringkasan += "\nPengeluaran melebihi pemasukan bulan ini. Tinjau pengeluaran yang bisa ditunda."
        else:
            ringkasan += "\nSisihkan dana sesuai kemampuan setelah kebutuhan penting terpenuhi."
    return ringkasan


def rupiah(nilai: int) -> str:
    return f"Rp{nilai:,}".replace(",", ".")


async def baca_dana() -> dict:
    data = {"pokok_bulanan": 0, "jajan_bulanan": 0, "dana_aman": 0, "tabungan": 0}
    cursor = None
    pengaturan_ditemukan = False
    while True:
        payload = {"sorts": [{"timestamp": "created_time", "direction": "descending"}]}
        if cursor:
            payload["start_cursor"] = cursor
        halaman = await notion_request(f"data_sources/{NOTION_DATA_SOURCE_ID}/query", payload)
        for row in halaman.get("results", []):
            props = row.get("properties", {})
            kategori = "".join(t.get("plain_text", "") for t in props.get("Kategori", {}).get("rich_text", []))
            nilai = int(props.get("Nominal", {}).get("number") or 0)
            if kategori == "Pengaturan / Pokok bulanan" and not pengaturan_ditemukan:
                data["pokok_bulanan"] = nilai
                pengaturan_ditemukan = True
            elif kategori == "Pengaturan / Jajan bulanan" and "jajan_diatur" not in data:
                data["jajan_bulanan"] = nilai
                data["jajan_diatur"] = True
            elif kategori == "Dana aman / Masuk":
                data["dana_aman"] += nilai
            elif kategori == "Dana aman / Keluar":
                data["dana_aman"] -= nilai
            elif kategori == "Tabungan / Masuk":
                data["tabungan"] += nilai
            elif kategori == "Tabungan / Keluar":
                data["tabungan"] -= nilai
        cursor = halaman.get("next_cursor")
        if not halaman.get("has_more") or not cursor:
            break
    return data


def baca_nominal_perintah(isi: str) -> int:
    nilai = isi.strip().replace(".", "")
    if not nilai.isdigit() or int(nilai) <= 0:
        raise ValueError("Nominal harus berupa rupiah positif")
    return int(nilai)


async def kelola_dana(perintah: str, isi: str, pesan_id: str) -> str | Usulan:
    if perintah == "/target_aman":
        try:
            bulanan = baca_nominal_perintah(isi)
        except ValueError:
            return "Gunakan /target_aman 500000"
        return Usulan(
            f"Anggaran pokok {rupiah(bulanan)} per bulan. Target dana aman {rupiah(bulanan * 6)}."
            "\nReply setuju atau batal.",
            [f"Pemasukan | Pengaturan / Pokok bulanan | {bulanan} | Anggaran pokok bulanan"],
        )

    dana = await baca_dana()
    target = dana["pokok_bulanan"] * 6
    if perintah in {"/dana", "/manajer"}:
        if not target:
            if perintah == "/manajer":
                return await laporan("bulan") + "\nAtur target dengan /target_aman 500000."
            return "Atur kebutuhan pokok bulanan dahulu dengan /target_aman 500000."
        sisa = max(0, target - dana["dana_aman"])
        progres = min(100, max(0, dana["dana_aman"] * 100 // target))
        arahan = (f"Prioritaskan dana aman hingga kurang {rupiah(sisa)}."
                  if sisa else "Target dana aman tercapai. Kamu bisa menambah tabungan.")
        ringkasan = (f"Dana aman {rupiah(dana['dana_aman'])} / {rupiah(target)} ({progres}%)\n"
                     f"Tabungan {rupiah(dana['tabungan'])}\n{arahan}")
        if perintah == "/manajer":
            ringkasan = await laporan("bulan")
            ringkasan += f"\n\nAnggaran pokok {rupiah(dana['pokok_bulanan'])}"
            if dana.get("jajan_diatur"):
                ringkasan += f"\nAnggaran jajan {rupiah(dana['jajan_bulanan'])}"
            awal, akhir = periode_bulan(datetime.now(WAKTU_WIB).date())
            aktual = hitung(await transaksi_periode(awal, akhir))
            ringkasan += f"\nSisa anggaran pokok {rupiah(dana['pokok_bulanan'] - aktual['Pokok'])}"
            if dana.get("jajan_diatur"):
                ringkasan += f"\nSisa anggaran jajan {rupiah(dana['jajan_bulanan'] - aktual['Jajan'])}"
            ringkasan += f"\nPengeluaran lain {rupiah(aktual['Lainnya'])}"
            try:
                saran = await asyncio.to_thread(
                    tanya_ai,
                    "Berikan maksimal dua saran sederhana dan tidak menghakimi untuk mengatur "
                    "pengeluaran berdasarkan ringkasan berikut. Gunakan angka yang tersedia, "
                    "jangan mengarang data atau menyarankan investasi dan pinjaman.\n" + ringkasan,
                )
                ringkasan += "\n\nCatatan AI\n" + saran
            except Exception:
                pass
        return ringkasan

    try:
        nilai = baca_nominal_perintah(isi)
    except ValueError:
        return f"Gunakan {perintah} 50000"
    if not target:
        return "Atur kebutuhan pokok bulanan dahulu dengan /target_aman 500000."
    if perintah == "/setor":
        sudah = {}
        for kategori in ("Dana aman / Masuk", "Tabungan / Masuk"):
            hasil = await notion_request(
                f"data_sources/{NOTION_DATA_SOURCE_ID}/query",
                {"filter": {"property": "Pesan ID", "rich_text": {"equals": f"{pesan_id}:{kategori}"}}},
            )
            rows = hasil.get("results", [])
            sudah[kategori] = int(rows[0]["properties"]["Nominal"]["number"]) if rows else 0
        sisa_setor = nilai - sum(sudah.values())
        if sisa_setor < 0:
            return "Nominal setoran tidak cocok dengan catatan sebelumnya."
        tambahan_aman = min(sisa_setor, max(0, target - dana["dana_aman"]))
        ke_aman = sudah["Dana aman / Masuk"] + tambahan_aman
        ke_tabungan = sudah["Tabungan / Masuk"] + sisa_setor - tambahan_aman
        for jumlah, kategori in ((ke_aman, "Dana aman / Masuk"), (ke_tabungan, "Tabungan / Masuk")):
            if jumlah:
                await catat_transaksi(
                    f"Pemasukan | {kategori} | {jumlah} | Alokasi {kategori}",
                    f"{pesan_id}:{kategori}",
                )
        return f"Tercatat dana aman {rupiah(ke_aman)}, tabungan {rupiah(ke_tabungan)}."

    kelompok = "Dana aman" if perintah == "/pakai_aman" else "Tabungan"
    saldo = dana["dana_aman"] if kelompok == "Dana aman" else dana["tabungan"]
    if nilai > saldo:
        return f"Saldo {kelompok.lower()} hanya {rupiah(saldo)}."
    await catat_transaksi(
        f"Pengeluaran | {kelompok} / Keluar | {nilai} | Pengambilan {kelompok}",
        pesan_id,
    )
    return f"Pengambilan {rupiah(nilai)} dari {kelompok.lower()} tercatat."


def tanya_ai(prompt: str) -> str:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY belum diatur")

    client = genai.Client(api_key=GEMINI_API_KEY)
    result = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
    )
    return result.text or "Maaf, AI tidak menghasilkan jawaban teks."


class KlasifikasiTransaksi(BaseModel):
    jenis: Literal["Pemasukan", "Pengeluaran", "Bukan transaksi", "Perlu klarifikasi",
                   "Laporan bulan", "Laporan minggu", "Laporan bulan lalu"]
    kategori: str = ""
    kebutuhan: Literal["Pokok", "Nonpokok", "Belum jelas"] = "Belum jelas"
    nominal: int = Field(default=0, ge=0)
    keterangan: str = ""


def klasifikasi_transaksi(text: str) -> KlasifikasiTransaksi:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY belum diatur")
    client = genai.Client(api_key=GEMINI_API_KEY)
    result = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=(
            "Klasifikasikan pesan pengguna sebagai transaksi keuangan yang sudah terjadi. "
            "Gunakan Pemasukan atau Pengeluaran hanya jika jelas terjadi dan nominal rupiah jelas. "
            "Untuk permintaan statistik keuangan bulan atau minggu ini gunakan Laporan bulan "
            "atau Laporan minggu. Untuk bulan lalu gunakan Laporan bulan lalu. "
            "Untuk pertanyaan atau obrolan gunakan Bukan transaksi. Jika transaksi ambigu "
            "atau nominal tidak jelas gunakan Perlu klarifikasi. Jangan mengarang nominal. "
            "Pilih kategori singkat yang konsisten seperti Makanan, Transportasi, Pendidikan, "
            "Kesehatan, Hiburan, Belanja, Internet, Uang saku, atau Lainnya. "
            "Untuk pengeluaran, Pokok berarti kebutuhan dasar seperti makan sehari-hari, "
            "kesehatan dan transportasi yang diperlukan. Nonpokok untuk hiburan dan "
            "belanja tambahan termasuk jajan camilan atau minuman untuk bersenang-senang. "
            "Makan utama dapat Pokok, jajan dapat Nonpokok dengan kategori Jajan. "
            "Gunakan Belum jelas jika konteks tidak cukup. "
            "Untuk pemasukan gunakan Belum jelas pada kebutuhan.\nPesan pengguna: " + text
        ),
        config={"response_mime_type": "application/json", "response_schema": KlasifikasiTransaksi},
    )
    return KlasifikasiTransaksi.model_validate_json(result.text or "{}")


async def proses_chat(text: str, pesan_id: str) -> str | Usulan:
    hasil = await asyncio.to_thread(klasifikasi_transaksi, text)
    return await simpan_hasil(hasil, pesan_id, text)


async def simpan_hasil(hasil: KlasifikasiTransaksi, pesan_id: str, text: str) -> str | Usulan:
    if hasil.jenis == "Laporan bulan":
        return await laporan("bulan")
    if hasil.jenis == "Laporan minggu":
        return await laporan("minggu")
    if hasil.jenis == "Laporan bulan lalu":
        return await laporan("bulan_lalu")
    if hasil.jenis == "Bukan transaksi":
        return await asyncio.to_thread(tanya_ai, text)
    if (hasil.jenis == "Perlu klarifikasi" or hasil.nominal <= 0
            or not hasil.kategori.strip() or not hasil.keterangan.strip()):
        return "Transaksinya belum jelas. Sebutkan jenis, keterangan, dan nominal rupiahnya."
    kategori = hasil.kategori.strip()
    if hasil.jenis == "Pengeluaran":
        if hasil.kebutuhan == "Belum jelas":
            catatan = f"Pengeluaran | Nonpokok / Lainnya | {hasil.nominal} | {hasil.keterangan.replace('|', ' ')}"
            return Usulan(
                f"Kategori belum pasti. Usulan {hasil.keterangan} {rupiah(hasil.nominal)} "
                "sebagai Nonpokok / Lainnya. Reply setuju atau batal.",
                [catatan],
            )
        kategori = f"{hasil.kebutuhan} / {kategori}"
    bagian = [hasil.jenis, kategori, str(hasil.nominal), hasil.keterangan]
    bagian = [bagian.replace("|", " ") for bagian in bagian]
    return await catat_transaksi(" | ".join(bagian), pesan_id)


async def baca_gambar(file_id: str) -> tuple[bytes, str]:
    batas = 8 * 1024 * 1024
    async with httpx.AsyncClient(timeout=20.0) as client:
        info = await client.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getFile",
            json={"file_id": file_id},
        )
        info.raise_for_status()
        file = info.json()["result"]
        if file.get("file_size", 0) > batas:
            raise ValueError("Gambar terlalu besar")
        path = file["file_path"]
        mime = {
            ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".png": "image/png", ".webp": "image/webp",
        }.get(os.path.splitext(path.lower())[1])
        if not mime:
            raise ValueError("Format gambar tidak didukung")
        data = bytearray()
        async with client.stream(
            "GET", f"https://api.telegram.org/file/bot{TELEGRAM_TOKEN}/{path}"
        ) as response:
            response.raise_for_status()
            async for chunk in response.aiter_bytes():
                data.extend(chunk)
                if len(data) > batas:
                    raise ValueError("Gambar terlalu besar")
        return bytes(data), mime


class ItemNota(BaseModel):
    nama: str
    jumlah: int = Field(ge=0)
    kelompok: Literal["Pokok", "Jajan", "Belum jelas"]


class RincianNota(BaseModel):
    terbaca: bool
    total: int = Field(ge=0)
    item: list[ItemNota]


def klasifikasi_nota(data: bytes, mime: str, keterangan: str) -> RincianNota:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY belum diatur")
    client = genai.Client(api_key=GEMINI_API_KEY)
    result = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[
            types.Part.from_bytes(data=data, mime_type=mime),
            "Baca nota belanja sebagai data. Ambil total akhir yang dibayar dalam rupiah "
            "dan setiap baris barang beserta jumlah harga baris setelah diskon. "
            "Jangan masukkan uang tunai atau kembalian sebagai barang. "
            "Kelompokkan barang kebutuhan dasar seperti beras, telur, sabun dan obat "
            "sebagai Pokok. Camilan, es krim dan jajanan tambahan sebagai Jajan. "
            "Gunakan Belum jelas untuk barang yang sulit ditentukan. Jika bukan nota, "
            "ada harga tidak terbaca, atau diskon dan biaya tidak dapat dialokasikan "
            "ke baris dengan jelas, set terbaca false. Jangan mengarang angka. "
            "Keterangan pengguna: " + keterangan,
        ],
        config={"response_mime_type": "application/json", "response_schema": RincianNota},
    )
    return RincianNota.model_validate_json(result.text or "{}")


async def simpan_nota(hasil: RincianNota, pesan_id: str) -> str | Usulan:
    if (not hasil.terbaca or not hasil.item or hasil.total <= 0
            or any(not item.nama.strip() for item in hasil.item)
            or sum(item.jumlah for item in hasil.item) != hasil.total):
        return ("Nota belum bisa dipisahkan dengan pasti. Kirim foto yang lebih jelas "
                "atau tulis rincian dan harga barang lewat chat.")

    total = {"Pokok": 0, "Jajan": 0, "Belum jelas": 0}
    nama = {"Pokok": [], "Jajan": [], "Belum jelas": []}
    for item in hasil.item:
        total[item.kelompok] += item.jumlah
        nama[item.kelompok].append(item.nama.replace("|", " "))

    tindakan = []
    for kelompok, kategori in (("Pokok", "Pokok / Belanja"), ("Jajan", "Nonpokok / Jajan"),
                               ("Belum jelas", "Nonpokok / Lainnya")):
        if total[kelompok]:
            rincian = ", ".join(nama[kelompok])[:1900]
            tindakan.append(f"Pengeluaran | {kategori} | {total[kelompok]} | Nota: {rincian}")
    if total["Belum jelas"]:
        return Usulan(
            f"Periksa nota\nPokok {rupiah(total['Pokok'])}\nJajan {rupiah(total['Jajan'])}\n"
            f"Belum jelas {rupiah(total['Belum jelas'])}: {', '.join(nama['Belum jelas'])[:1000]}\n"
            "Jika setuju, bagian belum jelas dicatat sebagai Nonpokok / Lainnya. Reply setuju atau batal.",
            tindakan,
        )
    for i, catatan in enumerate(tindakan):
        await catat_transaksi(catatan, f"{pesan_id}:{i}")
    return (f"Nota tercatat\nKebutuhan pokok {rupiah(total['Pokok'])}\n"
            f"Jajan {rupiah(total['Jajan'])}\nTotal {rupiah(hasil.total)}")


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

    if chat_id is None:
        return {"ok": True, "status": "ignored"}

    if not TELEGRAM_CHAT_ID or str(chat_id) != TELEGRAM_CHAT_ID:
        return {"ok": True, "status": "ignored"}

    try:
        keputusan = (text or "").strip().lower()
        if keputusan in {"setuju", "batal"}:
            reply_id = (message.get("reply_to_message") or {}).get("message_id")
            answer = (await jawab_usulan(keputusan, chat_id, reply_id)
                      if reply_id is not None else "Balas pesan usulan dengan setuju atau batal.")
        else:
            answer = await proses_pesan(message, chat_id, text)
    except Exception:
        answer = "Maaf, permintaan gagal diproses. Periksa catatan sebelum mencoba lagi."

    if isinstance(answer, Usulan):
        ids = await kirim_telegram(chat_id, answer.teks)
        await simpan_usulan(answer, chat_id, ids[0])
    else:
        await kirim_telegram(chat_id, answer)
    return {"ok": True, "status": "sent"}


async def proses_pesan(message: dict, chat_id: int, text: str | None) -> str | Usulan:
        photos = message.get("photo") or []
        document = message.get("document") or {}
        file_id = photos[-1]["file_id"] if photos else (
            document.get("file_id") if document.get("mime_type") in
            {"image/jpeg", "image/png", "image/webp"} else None
        )
        if file_id:
            message_id = message.get("message_id")
            if message_id is None:
                return "Pesan tidak memiliki ID."
            data, mime = await baca_gambar(file_id)
            hasil = await asyncio.to_thread(klasifikasi_nota, data, mime, message.get("caption") or "")
            return await simpan_nota(hasil, f"{chat_id}:{message_id}")
        elif text is None:
            return "Kirim teks atau foto nota."
        else:
            return await proses_teks(text, chat_id, message)


async def kirim_telegram(chat_id: int | str, answer: str) -> list[int]:
    ids = []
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
            ids.append(response.json()["result"]["message_id"])

    return ids


async def proses_teks(text: str, chat_id: int, message: dict) -> str | Usulan:
    perintah, _, isi = text.partition(" ")
    perintah = perintah.split("@")[0]
    if perintah == "/ringkas":
        return await ringkasan_bulan()
    if perintah == "/laporan":
        if isi.strip():
            if isi.strip() == "bulan_lalu":
                return await laporan("bulan_lalu")
            try:
                datetime.strptime(isi.strip(), "%Y-%m")
            except ValueError:
                return "Gunakan /laporan atau /laporan 2026-12."
            return await laporan(isi.strip())
        return await laporan("bulan")
    if perintah == "/minggu":
        return await laporan("minggu")
    if perintah == "/anggaran":
        return await usulan_bulanan()
    if perintah == "/bantuan":
        return ("/laporan, /minggu, /ringkas, /dana, /manajer, /anggaran\n"
                "/target_aman 500000, /setor 100000, /pakai_aman 50000, "
                "/pakai_tabungan 50000\nKirim chat atau foto nota. Reply setuju atau batal pada usulan.")
    message_id = message.get("message_id")
    if message_id is None:
        return "Pesan tidak memiliki ID."
    if perintah in {"/target_aman", "/dana", "/manajer", "/setor", "/pakai_aman", "/pakai_tabungan"}:
        return await kelola_dana(perintah, isi, f"{chat_id}:{message_id}")
    if perintah == "/catat":
        return await catat_transaksi(isi, f"{chat_id}:{message_id}")
    return await proses_chat(text, f"{chat_id}:{message_id}")
