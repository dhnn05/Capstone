# Konveksi 99 — Dashboard pembeli dan admin

Pembeli dapat mengisi beberapa produk custom dalam satu pesanan. Saat memilih **Setuju dan kirim ke admin**, server menyimpan semua produk dan ringkasan, lalu memberikan satu kode pesanan. Setelah itu, tombol **Lanjut ke WhatsApp admin** membuka chat ke **+62 818-0425-9638** dengan kode dan ringkasan lengkap yang sudah terisi. Pembeli menekan **Kirim** di WhatsApp.

## Menjalankan demo lokal

Ekstrak ZIP dan buka terminal di folder `konveksi99-dashboards`. Gunakan Python 3.10 atau lebih baru. Instal dependensi sekali dengan perintah berikut.

```powershell
py -m pip install -r requirements.txt
```

Di Windows, jalankan **Mulai_Dashboard.cmd**. Dari terminal, gunakan `python dashboard.py` dari environment yang berisi dependensi. Startup pertama melatih model dari data yang ada di dalam paket. Tunggu sampai terminal menampilkan **Application startup complete**.

| Halaman | Alamat lokal |
| --- | --- |
| Dashboard pembeli | http://127.0.0.1:8000/ |
| Dashboard admin | http://127.0.0.1:8000/admin |
| Dokumentasi API | http://127.0.0.1:8000/docs |

Kata sandi demo dibuat otomatis dan ditampilkan di terminal setiap kali server dijalankan. Untuk menggunakan kata sandi pilihan sendiri, atur variabel lingkungan `KONVEKSI99_ADMIN_PASSWORD` sebelum menyalakan server. Jika port 8000 sudah dipakai, jalankan `python dashboard.py --port 8001` dan buka alamat dengan port 8001.

## Mencoba alur pesanan

1. Dari dashboard pembeli, ketik **mau pesan 30 kaos dan 20 ID Card**. Lengkapi kaos dengan **cotton combed** dan **S 10, M 20**, lalu isi ukuran ID Card dengan **8,6 x 5,4 cm**. Untuk menambah produk satu per satu, pilih **Tambah produk** atau ketik **tambah produk lanyard 15 pcs**.
2. Pilih tanggal pengambilan dan isi nama pemesan. Jam WIB bisa diisi jika sudah tahu. Nama dan jadwal berlaku untuk semua produk dalam pesanan tersebut. Bahan, jumlah, ukuran, warna, dan catatan dicatat per produk.
3. Periksa ringkasan. Untuk mengoreksi, misalnya ketik **ubah produk 1** lalu **warna: navy**. Ketik **hapus produk 2** untuk mengeluarkan satu produk. Pilih **Setuju dan kirim ke admin** ketika semua detail sesuai.
4. Masuk sebagai admin dan buka kode pesanan yang sama. Detail pesanan menampilkan semua produk. Bagian **Ringkasan untuk WhatsApp** memuat teks yang sama dengan ringkasan pembeli.
5. Kembali ke pembeli dan pilih **Lanjut ke WhatsApp admin**. Kode pesanan dan ringkasan sudah terisi. Desain, harga akhir, DP, pelunasan, dan konfirmasi jadwal dilanjutkan dengan admin. Perubahan status dari admin tampil di dashboard pembeli.

Pembeli juga bisa memilih **Kirim desain** atau **Pembayaran** sejak awal untuk berkonsultasi. Begitu pesanan disetujui, kedua tautan menyertakan kode dan ringkasan pesanan yang sama.

## Sambungan antardashboard

| Endpoint | Fungsi |
| --- | --- |
| `POST /chat` | Menerima `session_id` dan `text`. `draft.items` berisi semua produk. Saat siap diperiksa, respons memuat `order_summary`. Konfirmasi berhasil juga mengembalikan `order_code`, `tracking_token`, `handoff.url` untuk WhatsApp, dan `handoff_links` untuk desain dan pembayaran. |
| `GET /api/buyer/orders/{code}` | Membaca status satu pesanan dengan header `X-Order-Token` yang diterima setelah Setuju. |
| `POST /api/admin/session` | Masuk dengan kata sandi admin dan menerima cookie sesi. |
| `GET /api/admin/orders` | Melihat semua produk dalam tiap pesanan serta `order_summary` yang disimpan saat konfirmasi. |
| `PATCH /api/admin/orders/{code}` | Mengubah status. Kirim status pilihan sebagai `status` dan status yang sedang terlihat sebagai `expected_status`. |

Database demo ada di `data/orders.sqlite3` dan bertahan saat server dimulai ulang. Chat aktif disimpan di memori. Ringkasan pesanan terakhir dan token pelacakan bertahan saat tab pembeli dimuat ulang. Tombol **Chat baru** memulai sesi pembeli baru. Server demo berjalan di laptop dengan akses lokal secara bawaan. Integrasi dengan backend dan akun admin website produksi masih perlu dilakukan oleh tim FS.
