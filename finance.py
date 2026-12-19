"""Perhitungan laporan dan anggaran dalam rupiah."""

from collections import defaultdict
from datetime import date, timedelta
from statistics import median


def awal_minggu(hari: date) -> date:
    return hari - timedelta(days=hari.weekday())


def periode_bulan(hari: date) -> tuple[date, date]:
    awal = hari.replace(day=1)
    return awal, (awal + timedelta(days=32)).replace(day=1)


def bulan_sebelumnya(hari: date, jumlah: int = 3) -> list[tuple[date, date]]:
    akhir = hari.replace(day=1)
    periode = []
    for _ in range(jumlah):
        awal = (akhir - timedelta(days=1)).replace(day=1)
        periode.append((awal, akhir))
        akhir = awal
    return periode


def kelompok(kategori: str) -> str:
    if kategori.startswith(("Pengaturan / ", "Dana aman / ", "Tabungan / ",
                            "Usulan / ", "Laporan / ")):
        return "Internal"
    if kategori.startswith("Pokok / "):
        return "Pokok"
    if kategori.startswith("Nonpokok / Jajan"):
        return "Jajan"
    return "Lainnya"


def hitung(rows: list[dict]) -> dict:
    hasil = {"pemasukan": 0, "pengeluaran": 0, "Pokok": 0, "Jajan": 0, "Lainnya": 0}
    kategori_total = defaultdict(int)
    for row in rows:
        kategori = row["kategori"]
        grup = kelompok(kategori)
        if grup == "Internal":
            continue
        nilai = row["nominal"]
        if row["jenis"] == "Pemasukan":
            hasil["pemasukan"] += nilai
        elif row["jenis"] == "Pengeluaran":
            hasil["pengeluaran"] += nilai
            hasil[grup] += nilai
            kategori_total[kategori] += nilai
    hasil["kategori"] = dict(kategori_total)
    return hasil


def usulan_anggaran(bulanan: list[list[dict]]) -> dict:
    """Median per kelompok dari bulan lengkap yang memiliki catatan."""
    ringkasan = [hitung(rows) for rows in bulanan if any(
        kelompok(row["kategori"]) != "Internal" for row in rows
    )]
    if not ringkasan:
        return {"bulan": 0, "Pokok": 0, "Jajan": 0, "Lainnya": 0}
    return {
        "bulan": len(ringkasan),
        **{grup: int(median(r[grup] for r in ringkasan))
           for grup in ("Pokok", "Jajan", "Lainnya")},
    }
