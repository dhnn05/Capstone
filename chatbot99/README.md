# Chatbot Pemesanan Konveksi 99

Chatbot lokal untuk menjawab pertanyaan katalog, membantu pelanggan membuat draf, dan menyerahkannya ke admin setelah pelanggan menyetujui ringkasan. Model dan katalog berjalan di komputer yang menjalankan FastAPI, tanpa API key.

## Cara menjalankan

Ekstrak ZIP ke folder baru, lalu buka terminal di folder `chatbot99` yang berisi `app.py`. Gunakan Python 3.10 atau lebih baru.

```bash
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# macOS atau Linux, pilih perintah ini sebagai gantinya
# source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app:app
```

Di Windows, jika PowerShell memblokir aktivasi, jalankan dua perintah terakhir dengan `.venv\Scripts\python.exe` sebagai pengganti `python`.

Buka [halaman chat](http://localhost:8000), [dokumentasi API](http://localhost:8000/docs), atau [daftar draf](http://localhost:8000/drafts). Model intent dilatih otomatis saat aplikasi pertama kali membutuhkannya. Untuk menyiapkannya sebelum demo, jalankan `python train.py`.

## Coba alur ini

| Pesan | Hasil yang diharapkan |
|---|---|
| Mau pesan kaos kak | Bot membuka draf kaos. |
| Kalau 24 pcs harganya berapa? | Bot menjelaskan kebijakan harga. Angka 24 dipakai sebagai konteks pertanyaan. |
| Kalau jersey bahannya apa aja? | Bot menampilkan bahan jersey dan mempertahankan draf kaos. |
| Lanjut | Bot kembali ke draf kaos. |
| Catat Combed 1 kaos S ya, DP berapa? | Bot mencatat 1 kaos Combed ukuran S dan menjawab pertanyaan DP. |
| Masukkan tenggat dan nama, lalu balas `setuju` | Bot menyimpan draf yang sudah ditinjau. |

Untuk satu ukuran dengan jumlah draf lebih dari satu, bot bisa meminta konfirmasi. Tulis `semuanya M` jika seluruh pesanan berukuran M atau `S 5, M 7` untuk membagi ukuran. Bot juga membaca format seperti `S5` atau `S nya 5 dan XL nya 3` serta bisa melengkapi ukuran bertahap saat total pesanan sudah diketahui. Pisahkan kalimat tanya dan instruksi draf dengan tanda baca untuk membantu bot memahami pesan campuran.

Untuk usulan pengiriman seperti `bisa kirim hari Minggu tanggal 29`, bot menyebut tanggal lengkap dan meminta konfirmasi sebelum mencatat tenggat. Jadwal produksi dan pengiriman dikonfirmasi admin. Nama bisa ditulis seperti `nama saya Raka` dan tanggal lengkap seperti `29 November 2026`.

## Katalog dan kebijakan toko

Edit `data/products.json`, lalu restart server. Produk, bahan, ukuran, DP, alur desain, dan ketentuan pengiriman berasal dari data awal Konveksi 99. Harga per pesanan dikonfirmasi admin.

| Data tambahan yang bisa diisi | Letak |
|---|---|
| Karakter bahan dan pemakaian yang sesuai | Tambahkan `detail` pada bahan yang sudah diverifikasi admin. |
| Ketentuan minimal pesanan atau estimasi pengerjaan | Isi `minimum_order_note` atau `lead_time_note` di `store` atau objek produk. |
| Pilihan terlaris yang sudah dihitung | Isi `store.sales_summary` dengan kunci kode produk seperti `KAOS` atau `all`, dan nilai yang berisi `name` serta `period`. |

Topik tanpa data terverifikasi diarahkan ke admin. Tabel ukuran yang masih sementara ditandai pada jawabannya.

## Training dan pengujian

| File | Isi |
|---|---|
| `data/intents.csv` | 352 kalimat latih berlabel yang mencakup 14 intent. |
| `data/test_cases.csv` | 64 kalimat uji intent. Data ini diperiksa terhadap data latih setelah normalisasi. |
| `data/dialogue_cases.json` | 31 skenario percakapan yang memeriksa jawaban dan isi draf. |
| `dialogue.py`, `engine.py` | Penanganan pertanyaan, instruksi, konteks produk, dan status draf. |
| `order_parser.py`, `knowledge.py` | Ekstraksi detail pesanan dan jawaban berdasarkan katalog. |
| `data/unlabeled.csv` | Sampel pesan dengan estimasi keyakinan rendah untuk ditinjau saat menemukan kesalahan klasifikasi. |

```bash
python train.py
python evaluate.py
python -m unittest discover -s tests -p test_dialogues.py
python -m pytest
```

`evaluate.py` mengukur klasifikasi intent pada kalimat tunggal. Pengujian percakapan lewat API memeriksa apakah bot menjawab pertanyaan dan apakah draf berubah sesuai maksud. Saat menambah data, simpan contoh dari satu percakapan atau kelompok parafrasanya pada bagian yang sama. Tinjau label dan samarkan identitas sebelum memakai chat pelanggan. Setelah melatih ulang atau mengubah katalog, restart aplikasi.

### Alternatif Google Colab

1. Buka `colab_training.ipynb` di [Google Colab](https://colab.research.google.com).
2. Jalankan `python -m pip show scikit-learn` di komputer lokal dan masukkan versinya ke variabel `SKLEARN_VERSION` pada sel kode pertama.
3. Jalankan sel notebook berurutan. Saat diminta, unggah `nlp.py`, `train.py`, `data/intents.csv`, dan `data/test_cases.csv` dari proyek versi ini.
4. Salin hasil `model.joblib` ke folder proyek dan restart server. Aplikasi membuat ulang model bila versi scikit-learn atau isi data latih tidak cocok.

## Kontrak API

Request `POST /chat`:
```json
{ "session_id": "u1", "text": "mau pesan kaos" }
```
Response:
```json
{
  "reply": "teks balasan bot",
  "intent": "buat_pesanan",
  "state": "mengumpulkan_data",
  "confidence": 1.0,
  "draft": {
    "customer_name": null,
    "deadline": null,
    "items": [{
      "product_code": "KAOS", "material_code": null, "color_name": null, "quantity": null,
      "size_mode": "chart", "size_chart_id": "KAOS", "sizes": null, "custom_spec": null,
      "notes": null, "unit_price_estimate": null
    }],
    "total_estimate": null
  },
  "missing_fields": ["material_code", "sizes", "deadline", "customer_name"],
  "warnings": [],
  "ready_to_submit": false
}
```
- `state`: `null`, `mengumpulkan_data`, `menunggu_persetujuan`, atau `selesai`.
- Tanggal memakai format `yyyymmdd` (string), contoh `20261220`.
- `size_mode`: `chart` (jumlah per ukuran di `sizes`), `custom` (ID card, di `custom_spec`), `none` (lanyard).
- Saat pelanggan menyetujui, respons memuat `order_code`.
- `can_resume` muncul setelah FAQ ketika draf siap dilanjutkan. `size_confirmation_pending` dan `date_confirmation_pending` menandai konfirmasi ukuran atau tenggat.
- `intent` untuk pesan campuran yang mengisi draf adalah `buat_pesanan`. Jawaban FAQ ikut disampaikan di `reply`.

## Menghubungkan ke dashboard

Draf selalu disimpan ke `data/drafts.jsonl`. Jika dashboard sudah punya endpoint, atur
environment variable `DASHBOARD_URL` (alamat `POST`), maka draf juga dikirim ke sana.
Kegagalan kirim tidak menghapus draf.

```bash
# Windows (PowerShell):  $env:DASHBOARD_URL="http://localhost:9000/api/orders/draft"
# Mac/Linux:             export DASHBOARD_URL="http://localhost:9000/api/orders/draft"
```

## Penggunaan versi ini

- Draf berisi satu jenis produk. Buat draf terpisah untuk jenis produk lain.
- Harga, penagihan DP, dan persetujuan produksi dikelola admin.
- Aplikasi berjalan melalui web lokal. Sesi aktif ada di memori proses. Draf yang sudah disetujui tersimpan di `data/drafts.jsonl`.
