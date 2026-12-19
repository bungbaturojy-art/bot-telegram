# Integrasi transaksi Notion

Database yang dibuat [Keuangan Bot Telegram](https://app.notion.com/p/43b92ae0df4b8137944eddc9efafc956).
ID data source untuk `NOTION_DATA_SOURCE_ID` adalah `43b92ae0-df4b-81ad-9110-000bc2f3d097`.
Tampilan **Ringkasan keuangan** menjumlahkan nominal menurut jenis transaksi.

Database yang digunakan bot memerlukan properti berikut.

| Nama | Tipe |
| --- | --- |
| Nama | Title |
| Tanggal | Date |
| Jenis | Select dengan pilihan Pemasukan dan Pengeluaran |
| Kategori | Rich text |
| Nominal | Number, rupiah |
| Pesan ID | Rich text |

Hubungkan database ke integrasi Notion yang dapat membaca dan membuat halaman. Atur `NOTION_TOKEN` dan `NOTION_DATA_SOURCE_ID` di environment Vercel. ID yang dibutuhkan adalah ID data source database.

Perintah Telegram yang tersedia untuk chat yang diizinkan

## Laporan dan konfirmasi

- `/laporan` menampilkan laporan bulan berjalan. Gunakan `/laporan 2026-12` atau `/laporan bulan_lalu` untuk periode lain.
- `/minggu` menampilkan laporan minggu berjalan sejak Senin.
- `/anggaran` mengusulkan anggaran dari median tiga bulan lengkap terakhir yang memiliki catatan.
- Reply pesan usulan dengan `setuju` atau `batal`. Usulan disimpan di Notion sampai diselesaikan.
- `/manajer` menampilkan laporan dan sisa anggaran. `/bantuan` menampilkan perintah.

Vercel Schedules dijadwalkan setiap Senin pukul 07.00 WIB untuk laporan minggu sebelumnya. Jadwal mulai berlaku setelah deployment Vercel. Catatan periode pengiriman mengurangi pengiriman ganda saat tugas diulang. Jika pengiriman berhasil tetapi pencatatan status gagal, pengulangan masih dapat mengirim laporan lagi.

Pengaturan, alokasi, usulan, dan status laporan memakai kategori khusus di database yang sama. Usulan menyimpan tindakan dalam isi halaman dan menggunakan ID pesan bot untuk menghubungkan reply. Periksa hasil di Telegram setelah deployment.

## Dana aman dan manajer keuangan

- `/target_aman 500000` menetapkan anggaran kebutuhan pokok bulanan. Target dana aman menjadi 6 × anggaran tersebut.
- `/setor 100000` mencatat uang yang sudah disisihkan. Dana aman diisi sampai target, lalu sisanya masuk tabungan.
- `/dana` menampilkan saldo dana aman, progres target, dan tabungan.
- `/manajer` menampilkan progres, ringkasan bulan berjalan, pengeluaran pokok dan jajan, serta saran berdasarkan catatan.
- `/pakai_aman 50000` dan `/pakai_tabungan 50000` mencatat pengambilan dari pos terkait. Catat pengeluaran sebenarnya secara terpisah jika uang tersebut dibelanjakan.

Pengaturan dan perpindahan pos disimpan sebagai baris dengan kategori khusus di database yang sama. Ringkasan bot mengecualikan baris tersebut dari pemasukan dan pengeluaran. Filter kategori yang dimulai dengan Pengaturan /, Dana aman /, dan Tabungan / pada grafik transaksi Notion agar total grafik tidak mencampur alokasi dengan pemasukan.

Pencatatan otomatis dapat dilakukan dengan pesan biasa

- "Tadi beli makan siang 25 ribu" dicatat sebagai Pengeluaran dengan kategori Pokok / Makanan.
- "Beli skin game 40 ribu" dicatat sebagai Pengeluaran dengan kategori Nonpokok / Hiburan.
- "Dapat uang saku 100 ribu" dicatat sebagai Pemasukan dengan kategori Uang saku.

Jika nominal atau jenis kebutuhan belum jelas, bot meminta penjelasan sebelum mencatat. Gemini memperkirakan kategori dari konteks pesan dan hasilnya bisa dikoreksi di Notion.

Jajan seperti camilan dan minuman tambahan dicatat sebagai Nonpokok / Jajan. Makan utama dan kebutuhan dasar dapat dicatat sebagai Pokok sesuai konteks.

Kirim foto nota atau screenshot sebagai foto atau file JPEG, PNG, atau WebP hingga 8 MB. Gemini membaca harga setiap baris dan memisahkan kebutuhan pokok dan jajan. Bot mencatat dua kelompok sebagai transaksi terpisah dengan referensi pesan yang sama. Jumlah harga baris harus cocok dengan total nota. Jika harga, diskon, atau kategori tidak jelas, bot meminta foto atau rincian yang lebih jelas. Periksa hasil pencatatan di Notion.

- `/catat pengeluaran | Makanan | 25000 | Makan siang`
- `/catat pemasukan | Uang saku | 100000 | Uang saku`
- `/ringkas` menampilkan pemasukan, pengeluaran, dan saldo bulan berjalan menurut WIB.

Tampilan tabel Notion menampilkan transaksi. Untuk melihat total, gunakan kalkulasi Sum pada kolom Nominal setelah memfilter Jenis dan Tanggal. Grafik per kategori dapat ditambahkan melalui tampilan Chart di Notion.
