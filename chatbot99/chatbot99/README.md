# Chatbot Pemesanan Konveksi 99

Chatbot yang membantu pelanggan membuat **draf pesanan** dan menjawab pertanyaan umum
(bahan, ukuran, cara order, DP). Draf dicek dan dikonfirmasi pengelola; chatbot tidak menetapkan harga.

## Cara menjalankan

1. Pasang Python 3.10 atau lebih baru.
2. Buka terminal di folder ini, lalu:

```bash
python -m venv .venv
# Windows:  .venv\Scripts\activate
# Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
python train.py                  # melatih model (opsional, otomatis dilakukan saat pertama kali jalan)
python -m pytest                 # menjalankan pengujian
uvicorn app:app --reload         # menjalankan server
```

3. Buka http://localhost:8000 untuk mencoba chat.
   Dokumentasi API otomatis ada di http://localhost:8000/docs.
   Draf yang tersimpan bisa dilihat di http://localhost:8000/drafts.

## Isi folder

| File | Fungsi |
|---|---|
| `data/products.json` | Produk, bahan, dan tabel ukuran dari katalog UMKM (ubah di sini, bukan di kode) |
| `data/intents.csv` | Contoh kalimat untuk melatih model. Tambah contoh lalu jalankan `python train.py` |
| `nlp.py` | Pembersihan teks chat (singkatan, tanda baca) |
| `train.py` | Melatih model pengenal maksud (TF-IDF + Logistic Regression) |
| `knowledge.py` | Pencarian produk/bahan dan jawaban FAQ |
| `order_parser.py` | Mengambil nama, produk, bahan, ukuran, jumlah, dan tanggal dari teks |
| `engine.py` | Alur percakapan dan penyimpanan draf |
| `app.py` | Server FastAPI (`POST /chat`) |
| `chat.html` | Halaman chat untuk demo |
| `colab_training.ipynb` | Notebook untuk training di Google Colab (menghasilkan `model.joblib`) |
| `evaluate.py` | Mengukur akurasi dan menampilkan kalimat yang salah ditebak |
| `data/test_cases.csv` | Kalimat uji terpisah (tidak dipakai melatih). Tambahkan chat asli di sini |
| `data/unlabeled.csv` | Dibuat otomatis: pesan yang dijawab dengan keyakinan rendah, untuk diberi label |
| `tests/` | Pengujian otomatis |

## Training di Google Colab

Training bisa dilakukan di Google Colab, lalu hasilnya dipakai di komputer sendiri.

1. Cek versi scikit-learn di komputer: `pip show scikit-learn`.
2. Buka https://colab.research.google.com, pilih File > Upload notebook, lalu pilih `colab_training.ipynb`.
3. Isi `SKLEARN_VERSION` di sel pertama dengan versi tadi, lalu Runtime > Run all.
4. Unggah `nlp.py`, `data/intents.csv`, dan `data/test_cases.csv` saat diminta.
5. `model.joblib` terunduh otomatis. Salin ke folder ini (timpa), lalu restart server.

Jika `model.joblib` rusak atau versinya tidak cocok, chatbot otomatis melatih ulang dari `data/intents.csv`.

## Meningkatkan akurasi

Siklus perbaikan yang disarankan:

1. Coba chatbot, catat pesan yang dijawab keliru.
2. Buka `data/unlabeled.csv` (terisi otomatis), isi kolom `intent_yang_benar`, lalu salin baris tersebut ke `data/intents.csv` (kolom `text,intent`).
3. Jalankan `python train.py` lalu `python evaluate.py`.
4. Salin sebagian kalimat nyata ke `data/test_cases.csv` (jangan masuk ke `intents.csv`) agar angka akurasi tetap jujur.

Maksud yang dikenali: `buat_pesanan`, `tanya_bahan`, `tanya_ukuran`, `tanya_cara_order`, `tanya_dp`,
`tanya_harga`, `tanya_rekomendasi`, `tanya_produk`, `lainnya`.
Data pesanan (nama, ukuran, tanggal) dibaca oleh aturan di `order_parser.py`, bukan model. Untuk memperbaikinya,
tambahkan pola di file itu beserta satu pengujian di `tests/`.

## Kontrak API (v0.2)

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
  "confidence": 0.96,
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
- Saat pelanggan menyetujui, response memuat tambahan `order_code`.

## Menghubungkan ke dashboard

Draf selalu disimpan ke `data/drafts.jsonl`. Jika dashboard sudah punya endpoint, atur
environment variable `DASHBOARD_URL` (alamat `POST`), maka draf juga dikirim ke sana.
Kegagalan kirim tidak menghapus draf.

```bash
# Windows (PowerShell):  $env:DASHBOARD_URL="http://localhost:9000/api/orders/draft"
# Mac/Linux:             export DASHBOARD_URL="http://localhost:9000/api/orders/draft"
```

## Batasan saat ini

- Satu pesanan untuk satu produk. Produk lain dipesan terpisah.
- Chatbot hanya membuat draf. Harga, DP, nota, dan order report dikerjakan admin.
- Dijalankan di halaman web simulasi, belum terhubung ke WhatsApp.
- Size chart hanya ada untuk kaos, kemeja/PDH, dan jersey. Produk lain memakai ukuran sementara
  (`sizes_confirmed: false` di `products.json`) sampai UMKM mengonfirmasi.
- Warna kain belum didukung.
- Sesi percakapan disimpan di memori dan hilang saat server dimulai ulang.
- Model dilatih dari contoh kalimat buatan sendiri. Tambahkan chat asli (nama dan nomor telepon disamarkan) agar lebih akurat.
