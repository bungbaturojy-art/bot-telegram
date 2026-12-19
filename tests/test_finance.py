import unittest
from datetime import date

from finance import awal_minggu, bulan_sebelumnya, hitung, usulan_anggaran


class FinanceTests(unittest.TestCase):
    def test_month_and_week_boundaries(self):
        self.assertEqual(awal_minggu(date(2027, 1, 1)), date(2026, 12, 28))
        self.assertEqual(bulan_sebelumnya(date(2027, 1, 15), 1),
                         [(date(2026, 12, 1), date(2027, 1, 1))])

    def test_totals_exclude_internal_records(self):
        rows = [
            {"jenis": "Pemasukan", "kategori": "Uang saku", "nominal": 100000},
            {"jenis": "Pengeluaran", "kategori": "Pokok / Belanja", "nominal": 25000},
            {"jenis": "Pengeluaran", "kategori": "Nonpokok / Jajan", "nominal": 10000},
            {"jenis": "Pemasukan", "kategori": "Dana aman / Masuk", "nominal": 50000},
            {"jenis": "Pemasukan", "kategori": "Pengaturan / Pokok bulanan", "nominal": 600000},
        ]
        hasil = hitung(rows)
        self.assertEqual(hasil["pemasukan"], 100000)
        self.assertEqual(hasil["pengeluaran"], 35000)
        self.assertEqual(hasil["Pokok"], 25000)
        self.assertEqual(hasil["Jajan"], 10000)
        self.assertEqual(usulan_anggaran([rows, [], rows])["bulan"], 2)

    def test_empty_history(self):
        self.assertEqual(usulan_anggaran([[], [], []])["bulan"], 0)


if __name__ == "__main__":
    unittest.main()
