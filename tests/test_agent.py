import unittest
from unittest.mock import AsyncMock, patch

with patch("dotenv.load_dotenv"):
    from api import index


class AgentTests(unittest.IsolatedAsyncioTestCase):
    async def test_receipt_splits_and_checks_total(self):
        receipt = index.RincianNota(terbaca=True, total=18000, item=[
            index.ItemNota(nama="Telur", jumlah=10000, kelompok="Pokok"),
            index.ItemNota(nama="Keripik", jumlah=8000, kelompok="Jajan"),
        ])
        with patch.object(index, "catat_transaksi", new_callable=AsyncMock) as save:
            result = await index.simpan_nota(receipt, "test")
            self.assertEqual(save.await_count, 2)
            self.assertIn("Rp18.000", result)
            receipt.total = 19000
            save.reset_mock()
            await index.simpan_nota(receipt, "test")
            save.assert_not_awaited()

    async def test_budget_requires_reply(self):
        with patch.object(index, "transaksi_periode", new_callable=AsyncMock) as rows:
            rows.return_value = [{"jenis": "Pengeluaran", "kategori": "Pokok / Makanan", "nominal": 500000}]
            proposal = await index.usulan_bulanan()
            self.assertIsInstance(proposal, index.Usulan)
            self.assertIn("Rp3.000.000", proposal.teks)
            self.assertEqual(rows.await_count, 3)

    async def test_manual_target_is_proposal(self):
        proposal = await index.kelola_dana("/target_aman", "500000", "test")
        self.assertIsInstance(proposal, index.Usulan)
        self.assertIn("Rp3.000.000", proposal.teks)

    async def test_ambiguous_receipt_requires_confirmation(self):
        receipt = index.RincianNota(terbaca=True, total=10000, item=[
            index.ItemNota(nama="Barang", jumlah=10000, kelompok="Belum jelas"),
        ])
        with patch.object(index, "catat_transaksi", new_callable=AsyncMock) as save:
            proposal = await index.simpan_nota(receipt, "test")
            self.assertIsInstance(proposal, index.Usulan)
            save.assert_not_awaited()

    async def test_reply_applies_pending_only_once(self):
        import json

        row = {"id": "page", "properties": {"Kategori": {
            "rich_text": [{"plain_text": "Usulan / Menunggu"}]}}}
        blocks = {"results": [{"paragraph": {"rich_text": [{"plain_text": json.dumps([
            "Pemasukan | Pengaturan / Pokok bulanan | 500000 | Anggaran"
        ])}]}}]}
        with patch.object(index, "cari_baris", new_callable=AsyncMock, return_value=[row]), \
             patch.object(index, "notion_request", new_callable=AsyncMock) as notion, \
             patch.object(index, "catat_transaksi", new_callable=AsyncMock) as save:
            notion.side_effect = [blocks, {}]
            await index.jawab_usulan("setuju", 123, 456)
            save.assert_awaited_once()
            row["properties"]["Kategori"]["rich_text"][0]["plain_text"] = "Usulan / Disetujui"
            save.reset_mock()
            await index.jawab_usulan("setuju", 123, 456)
            save.assert_not_awaited()

    async def test_cancel_does_not_apply(self):
        row = {"id": "page", "properties": {"Kategori": {
            "rich_text": [{"plain_text": "Usulan / Menunggu"}]}}}
        with patch.object(index, "cari_baris", new_callable=AsyncMock, return_value=[row]), \
             patch.object(index, "notion_request", new_callable=AsyncMock), \
             patch.object(index, "catat_transaksi", new_callable=AsyncMock) as save:
            self.assertIn("dibatalkan", await index.jawab_usulan("batal", 123, 456))
            save.assert_not_awaited()

    async def test_setoran_fills_emergency_before_savings(self):
        dana = {"pokok_bulanan": 100000, "dana_aman": 550000, "tabungan": 0}
        with patch.object(index, "baca_dana", new_callable=AsyncMock, return_value=dana), \
             patch.object(index, "notion_request", new_callable=AsyncMock, return_value={"results": []}), \
             patch.object(index, "catat_transaksi", new_callable=AsyncMock) as save:
            result = await index.kelola_dana("/setor", "80000", "test")
            self.assertIn("Rp50.000", result)
            self.assertIn("Rp30.000", result)
            self.assertEqual(save.await_count, 2)

    async def test_report_uses_recorded_totals(self):
        rows = [
            {"jenis": "Pemasukan", "kategori": "Uang saku", "nominal": 100000},
            {"jenis": "Pengeluaran", "kategori": "Nonpokok / Jajan", "nominal": 15000},
        ]
        with patch.object(index, "transaksi_periode", new_callable=AsyncMock, return_value=rows), \
             patch.object(index, "baca_dana", new_callable=AsyncMock,
                          return_value={"pokok_bulanan": 0, "dana_aman": 0, "tabungan": 0}):
            result = await index.laporan("bulan")
            self.assertIn("Rp85.000", result)
            self.assertIn("Jajan Rp15.000", result)

    async def test_weekly_skips_sent_period(self):
        from api import weekly

        with patch.object(weekly, "TELEGRAM_CHAT_ID", "123"), \
             patch.object(weekly, "cari_baris", new_callable=AsyncMock, return_value=[{}]), \
             patch.object(weekly, "kirim_telegram", new_callable=AsyncMock) as send:
            self.assertEqual((await weekly.weekly())["status"], "sudah_terkirim")
            send.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
