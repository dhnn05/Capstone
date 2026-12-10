# Konveksi 99 · API chatbot untuk tim FS

Backend website mengirim pesan ke API chatbot. Chatbot mengumpulkan detail pesanan, mendukung beberapa produk per pesanan, dan mengembalikan JSON ketika pembeli mengonfirmasi. Backend FS menyimpan JSON itu ke database website. Website pembeli dan admin membaca data yang sudah tersimpan melalui backend FS.

## Menjalankan API

Ekstrak paket, buka PowerShell di folder yang memiliki `api.py`, lalu jalankan dengan Python 3.10 atau lebih baru.

```powershell
python -m pip install -r .\requirements.txt
python .\api.py
```

API lokal tersedia di `http://127.0.0.1:8000`. Buka `/health` untuk memeriksa server dan `/docs` untuk mencoba API. Instalasi dependensi dilakukan sekali. Jika server demo lama masih berjalan, hentikan dengan Ctrl+C atau jalankan API baru dengan `python .\api.py --port 8001`.

Untuk akses antarserver, isi `KONVEKSI99_API_KEY` pada proses chatbot dan simpan nilai yang sama di environment backend FS. Backend FS mengirim header `Authorization: Bearer <KONVEKSI99_API_KEY>`. Gunakan jaringan privat atau HTTPS antarserver. Untuk uji melalui jaringan lokal, jalankan `python .\api.py --host 0.0.0.0` setelah variabel tersebut diatur. Kredensial layanan disimpan di backend FS.

## Alur integrasi

1. Website mengirim pesan pembeli ke backend FS. Backend FS meneruskan `POST /chat` dengan `{"session_id":"<ID sesi unik>", "text":"mau pesan 30 kaos dan 20 lanyard"}`. Gunakan ID yang sama untuk satu percakapan dan ID baru untuk sesi baru.
2. Selama pengisian detail, tampilkan `reply`, `draft`, dan pilihan berdasarkan `ready_to_submit`. Chatbot meminta nomor WhatsApp setelah nama pemesan jika nomor belum dicatat. Pembeli dapat menjawab dengan nomor langsung atau `nomor WA: <nomor>`. Perintah berlabel juga bisa dipakai untuk mengoreksi nomor sebelum konfirmasi. Saat pembeli memeriksa ringkasan dan memilih **Setuju**, kirim `"text": "setuju"` melalui sesi yang sama.
3. Jika respons memiliki `order`, backend FS menyimpan header pesanan dan seluruh `order.items` dalam satu transaksi. Pakai `order_code` sebagai kunci unik. Bila konfirmasi diulang, gunakan kode yang sama dan hindari menimpa status yang sudah diubah admin. Jika penulisan gagal, ulang dengan payload `order` yang sama.
4. Setelah database mengonfirmasi penyimpanan, website menampilkan kode pesanan dan tautan `handoff.url`. WhatsApp dibuka dengan ringkasan yang sudah terisi. Pembeli tetap menekan **Kirim**. Dashboard admin menampilkan pesanan melalui backend FS.

Mengirim ulang kalimat daftar beberapa produk yang sama dalam satu draf aktif tidak menambah baris lagi. Gunakan `tambah produk ...` untuk menambah produk secara sengaja, atau pakai `session_id` baru untuk memulai pengujian dari draf kosong.

## Waktu dan format data

| Field | Arti |
| --- | --- |
| `draft.customer_whatsapp` | Nomor WhatsApp pemesan atau `null` selama nomor belum dikumpulkan. Jika tercantum di `missing_fields`, bot masih membutuhkan nomor valid. |
| `order.customer_whatsapp` | Nomor WhatsApp pemesan yang wajib diisi sebelum konfirmasi. Format input mendukung `08…`, `628…`, atau `+628…` dengan spasi dan tanda hubung opsional. API menormalkan hasil ke string `+628…`. Validasi hanya memeriksa format nomor HP Indonesia. |
| `order.created_at` | Waktu server ketika pembeli menekan Setuju dan chatbot menerimanya. Format ISO 8601 dengan offset WIB. Contoh `2026-12-06T22:15:30+07:00`. Simpan sebagai `timestamptz` bila memakai PostgreSQL. |
| `order.deadline` | Tanggal target pengambilan dalam format `YYYYMMDD`. Contoh `20261220`. |
| `order.pickup_time` | Jam pengambilan WIB dalam format `HH:MM` jika diisi, atau `null`. |
| `order.items` | Daftar produk, termasuk bahan, jumlah, ukuran standar atau khusus, warna, dan catatan. `size_mode: "none"` berlaku untuk produk tanpa rincian ukuran seperti lanyard. |
| `order.order_summary` | Ringkasan final termasuk waktu pembuatan. Teks yang sama dipakai dalam tautan WhatsApp. |

File `openapi.json` memuat kontrak untuk tim FS. Bila tim sudah memakai SQL dari paket handoff lama, kolom `created_at` sudah tersedia. Skema lama perlu menyesuaikan produk `size_mode: "none"` dan menambahkan penyimpanan `pickup_time` serta `order_summary` bila kedua field itu akan ditampilkan di website.

Simpan `order.customer_whatsapp` sebagai teks pada header pesanan dan tampilkan di detail pesanan admin. Kolom bisa tetap nullable untuk pesanan lama. Gunakan field kontak ini untuk dashboard. Tautan handoff tetap menuju WhatsApp admin dan membawa ringkasan pesanan.

## Menjalankan model di server

Jalankan satu layanan API Python pada server yang bisa diakses oleh backend FS. Classifier dipanggil oleh layanan itu. Pada startup pertama, layanan melatih dan menyimpan cache model dari data dalam paket. Startup berikutnya memuat cache yang sesuai dengan versi dependensi dan data pelatihan. Sesi percakapan tersimpan di memori proses. Gunakan satu worker untuk versi ini. Jika layanannya dimulai ulang, percakapan aktif perlu dimulai kembali, sedangkan pesanan yang sudah ditulis ke database FS tetap ada.
