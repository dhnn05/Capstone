# Web-based Order Management System (OMS) — 99 Cloth Surabaya

> **Program:** Dicoding ASAH 2026 Capstone  
> **Tim:** A26-CS102  
> **Mitra UMKM:** 99 Cloth — Cabang Surabaya  
> **Status:** Prototype / Minimum Viable Product (MVP)  
> **Dokumen:** README utama proyek

## 1. Deskripsi Proyek

Web-based Order Management System (OMS) merupakan prototipe aplikasi berbasis web untuk membantu 99 Cloth cabang Surabaya mencatat, mengelola, memantau, dan merekapitulasi pesanan pelanggan secara lebih terstruktur.

Proyek ini dikembangkan berdasarkan kebutuhan pengelolaan pesanan dan koordinasi spesifikasi produk antara cabang Surabaya dengan vendor pusat di Tulungagung. Salah satu fitur pendukung yang direncanakan adalah chatbot berbasis NLP yang menerima teks pesanan, mengenali maksud pesan, mengekstrak informasi pesanan, dan menghasilkan **draf pesanan** untuk diperiksa oleh pengelola.

Prototipe menggunakan data sintetis dan chatbot dijalankan melalui simulator web. Proyek ini **tidak mengintegrasikan WhatsApp Business API pada lingkungan produksi** dan tidak terhubung langsung ke sistem internal vendor pusat.

## 2. Latar Belakang Masalah

Berdasarkan hasil wawancara dengan pihak 99 Cloth, proses penerimaan pesanan dilakukan melalui WhatsApp Business atau komunikasi langsung. Informasi pesanan kemudian direkap secara manual menggunakan spreadsheet atau perangkat pengolahan data sebelum dikoordinasikan dengan vendor pusat di Tulungagung.

Proses manual tersebut menambah beban administrasi pengelola cabang dan menimbulkan risiko ketidaksesuaian spesifikasi pesanan, misalnya jumlah atau ukuran produk. Oleh karena itu, tim mengembangkan prototipe OMS untuk memusatkan pencatatan pesanan dan mempermudah pemantauan informasinya.

## 3. Tujuan

1. Menyediakan pencatatan pesanan pelanggan dalam format yang terstruktur.
2. Memudahkan pengelola melihat detail dan status pesanan.
3. Membantu pembuatan rekapitulasi pesanan sebagai bahan koordinasi dengan vendor pusat.
4. Mengeksplorasi chatbot sebagai fitur pendukung untuk mengubah pesan teks menjadi draf pesanan yang dapat diperiksa pengelola.

## 4. Ruang Lingkup

### 4.1 Fitur utama OMS

- Form input dan penyimpanan pesanan.
- Daftar pesanan dan tampilan detail pesanan.
- Pembaruan serta pemantauan status pesanan.
- Rekapitulasi data pesanan dan ekspor apabila tersedia pada implementasi akhir.

### 4.2 Fitur pendukung chatbot

Chatbot merupakan fitur pendukung dan dikerjakan setelah alur utama OMS diprioritaskan. Cakupan prototipe chatbot:

- Menerima pesan teks melalui simulator web.
- Mengenali intent yang didukung, seperti `buat_pesanan`, `tanya_harga`, `tanya_bonus`, `faq`, dan `lainnya`.
- Mengekstrak informasi pesanan dari teks.
- Memeriksa kelengkapan dan konsistensi informasi, termasuk kesesuaian jumlah total dengan jumlah pada rincian ukuran.
- Meminta informasi tambahan apabila data belum lengkap.
- Menghasilkan draf berstatus `draft` untuk diperiksa dan dikonfirmasi oleh pengelola.

### 4.3 Di luar ruang lingkup

- Integrasi WhatsApp Business API pada lingkungan produksi.
- Integrasi langsung dengan sistem internal vendor pusat atau akses dashboard vendor.
- Pengiriman pesanan ke vendor secara otomatis.
- Pembayaran online dan pembuatan invoice otomatis.
- Penggunaan data pribadi pelanggan atau transaksi asli untuk pengembangan dan pengujian tanpa izin.
- Klaim bahwa prototipe telah terbukti meningkatkan omzet atau menghilangkan seluruh kesalahan operasional.

## 5. Pengguna Sasaran

Pengguna utama OMS adalah pengelola 99 Cloth cabang Surabaya yang menangani penerimaan, pencatatan, dan rekapitulasi pesanan pelanggan.

Chatbot ditujukan sebagai alat bantu untuk menyusun informasi awal pesanan. Hasil ekstraksi AI bukan pesanan final dan tetap memerlukan pemeriksaan manusia (*human-in-the-loop*).

## 6. Gambaran Alur Sistem

1. Pengelola membuka website OMS dan memilih simulator chatbot.
2. Pesan teks dimasukkan melalui antarmuka chat.
3. Frontend mengirimkan pesan ke layanan AI melalui endpoint `POST /chat`.
4. Layanan AI mengenali intent, mengekstrak entitas, dan memvalidasi hasilnya.
5. Layanan AI mengembalikan balasan serta draf pesanan dalam format JSON.
6. Frontend menampilkan balasan dan ringkasan draf kepada pengelola.
7. Pengelola memeriksa serta mengoreksi draf.
8. Setelah mekanisme integrasi disepakati, draf yang telah diperiksa diteruskan ke backend OMS untuk disimpan. Pengelola tetap bertanggung jawab atas konfirmasi pesanan.

> Catatan: alur penyimpanan draf melalui backend harus mengikuti kontrak API final yang disepakati AE dan FS. Endpoint penyimpanan OMS bukan pengganti endpoint pemrosesan chatbot.

## 7. Arsitektur dan Komponen

| Komponen | Tanggung jawab |
|---|---|
| Frontend | Menampilkan dashboard, form, daftar pesanan, dan simulator chat. |
| Backend OMS | Mengelola data pesanan, database, serta fungsi dashboard. |
| AI Service | Memproses teks, mengenali intent, mengekstrak entitas, memvalidasi data, dan mengembalikan draf. |
| Dataset | Menyediakan contoh pesan dan label untuk pelatihan serta pengujian model AI. |

### Teknologi AI Service

- **Python:** bahasa pemrograman layanan AI.
- **FastAPI:** menyediakan REST API untuk layanan chatbot.
- **Uvicorn:** menjalankan aplikasi FastAPI.
- **scikit-learn:** membangun model klasifikasi intent.
- **TF-IDF:** merepresentasikan teks sebagai fitur numerik untuk klasifikasi.
- **Logistic Regression:** model baseline klasifikasi intent sesuai rancangan awal.
- **Regular expression (`re`):** membantu ekstraksi pola terstruktur seperti jumlah dan tanggal.
- **pytest:** pengujian fungsi dan parser.

Teknologi frontend, backend OMS, dan database mengikuti implementasi final divisi Full-stack. Lengkapi bagian ini apabila stack telah diputuskan.

## 8. Struktur Repository

Struktur berikut merupakan **usulan struktur repository**. Sesuaikan nama folder dan file dengan implementasi aktual tim.

```text
.
├── frontend/                 # Aplikasi web dan simulator chatbot
├── backend/                  # Backend OMS dan akses database
├── chatbot/                  # Layanan AI/chatbot berbasis Python
│   ├── data/                 # Dataset sintetis dan data intent
│   │   └── intents.csv
│   ├── models/                # Artefak model hasil training
│   ├── tests/                 # Pengujian parser dan API
│   │   └── test_parser.py
│   ├── app.py                 # Aplikasi FastAPI dan endpoint
│   ├── nlp.py                 # Preprocessing dan prediksi intent
│   ├── train.py               # Pelatihan dan evaluasi model
│   ├── order_parser.py        # Ekstraksi serta validasi entitas pesanan
│   ├── faq.py                 # Respons FAQ/harga/bonus (jika diimplementasikan)
│   └── requirements.txt      # Dependensi Python untuk chatbot
├── docs/                      # Dokumen teknis, kontrak API, dan diagram
├── .gitignore
└── README.md
```

Jangan memasukkan file berisi credential, password, token, atau data pribadi ke repository. Dataset sintetis harus diberi label yang jelas sebagai data simulasi.

## 9. Persyaratan dan Instalasi Layanan Chatbot

### 9.1 Persyaratan

- Python versi 3.10 atau versi yang kompatibel dengan dependensi proyek.
- pip.
- Git.

### 9.2 Menyiapkan lingkungan Python

Buka terminal pada direktori repository, lalu masuk ke folder chatbot:

```bash
cd chatbot
```

Buat virtual environment:

```bash
python -m venv .venv
```

Aktifkan virtual environment.

**Windows PowerShell:**

```powershell
.venv\Scripts\Activate.ps1
```

**Windows Command Prompt:**

```cmd
.venv\Scripts\activate.bat
```

**Linux/macOS:**

```bash
source .venv/bin/activate
```

Instal dependensi:

```bash
pip install -r requirements.txt
```

### 9.3 Melatih model

Apabila dataset dan skrip training telah tersedia, jalankan:

```bash
python train.py
```

Skrip training diharapkan menghasilkan artefak model yang digunakan oleh layanan chatbot. Sesuaikan lokasi dan nama file model dengan implementasi aktual.

### 9.4 Menjalankan API chatbot

```bash
uvicorn app:app --reload --host 127.0.0.1 --port 8000
```

Layanan berjalan secara lokal pada:

- Base URL: `http://127.0.0.1:8000`
- Dokumentasi interaktif: `http://127.0.0.1:8000/docs`

Perintah di atas berlaku apabila file `app.py` berada di direktori kerja dan objek FastAPI di dalamnya bernama `app`.

### 9.5 Menjalankan pengujian

```bash
pytest
```

Jalankan pengujian setelah perubahan pada preprocessing, model, parser, validasi, atau endpoint.

## 10. Kontrak API Chatbot

Kontrak berikut adalah rancangan untuk komunikasi frontend dengan AI Service. Perubahan nama field atau format harus disepakati oleh AE, FS, dan DS sebelum integrasi.

### 10.1 Endpoint pemrosesan pesan

| Properti | Nilai |
|---|---|
| Method | `POST` |
| Path | `/chat` |
| Tujuan | Memproses pesan dan mengembalikan intent, balasan, serta draf jika pesan merupakan permintaan pesanan. |
| Content-Type | `application/json` |

**Contoh request:**

```json
{
  "session_id": "demo-001",
  "text": "Nama: Panitia PKKMB FIKK\nProduk: PDH\nJumlah: 50\nUkuran: S=10, M=20, L=15, XL=5\nTenggat: 20 Desember 2026"
}
```

**Contoh response (usulan format final dengan nama field konsisten):**

```json
{
  "intent": "buat_pesanan",
  "conversation_state": "draft_ready",
  "draft": {
    "customer_name": "Panitia PKKMB FIKK",
    "product": "PDH",
    "quantity": 50,
    "sizes": {
      "S": 10,
      "M": 20,
      "L": 15,
      "XL": 5
    },
    "order_date": "2026-11-13",
    "deadline": "2026-12-20",
    "order_status": "draft"
  },
  "missing_fields": [],
  "validation_errors": [],
  "reply": "Informasi pesanan berhasil diproses. Silakan periksa draf pesanan."
}
```

`order_date` pada contoh di atas merupakan ilustrasi tanggal penerimaan pesan. Dalam implementasi, nilainya harus diisi oleh sistem berdasarkan waktu penerimaan pesan, bukan ditebak oleh model AI.

**Contoh kondisi data belum lengkap:**

```json
{
  "intent": "buat_pesanan",
  "conversation_state": "awaiting_customer_info",
  "draft": {
    "customer_name": "Andi",
    "product": "Kaos",
    "quantity": 50,
    "sizes": null,
    "order_date": "2026-11-13",
    "deadline": null,
    "order_status": "draft"
  },
  "missing_fields": ["sizes", "deadline"],
  "validation_errors": [],
  "reply": "Mohon informasikan rincian ukuran dan tenggat waktu pesanan."
}
```

> **Penting:** dokumen serah terima awal masih memuat nama field berbahasa Indonesia pada contoh response dan bahasa Inggris pada payload ke OMS. Contoh di README ini adalah usulan penyelarasan. Konfirmasi dan tetapkan satu kontrak final bersama Afta (backend) dan Fauziah (dataset) sebelum kode frontend/backend diintegrasikan.

### 10.2 Intent yang direncanakan

| Intent | Deskripsi | Keluaran yang diharapkan |
|---|---|---|
| `buat_pesanan` | Pelanggan ingin membuat pesanan. | Ekstraksi entitas dan draf pesanan. |
| `tanya_harga` | Pelanggan menanyakan harga. | Balasan harga contoh jika datanya tersedia dan telah diberi label simulasi. |
| `tanya_bonus` | Pelanggan menanyakan bonus. | Balasan bonus contoh jika datanya tersedia dan telah diberi label simulasi. |
| `faq` | Pelanggan bertanya tentang informasi umum usaha atau cara pemesanan. | Balasan FAQ yang tersedia. |
| `lainnya` | Pesan tidak sesuai dengan intent yang didukung. | Balasan bahwa chatbot belum memahami pesan. |

`cek_status` bersifat opsional dan hanya dapat dijalankan apabila layanan memiliki akses ke data status pesanan dari backend OMS.

### 10.3 Endpoint terkait OMS

Endpoint berikut dimiliki backend OMS, bukan layanan AI. Format final dan URL harus dikonfirmasi dengan divisi Full-stack.

| Method | Path | Pemilik | Fungsi |
|---|---|---|---|
| `POST` | `/api/orders/draft` | Backend OMS | Menerima dan menyimpan draf pesanan yang telah diperiksa sesuai alur aplikasi. |

AI Service bertanggung jawab menghasilkan informasi terstruktur. Penyimpanan ke database dan perubahan status pesanan merupakan tanggung jawab backend OMS.

## 11. Aturan Data dan Validasi

- Format tanggal yang digunakan adalah `YYYY-MM-DD`.
- Rincian ukuran direpresentasikan sebagai object ukuran dan jumlah, misalnya `{"S": 10, "M": 20}`.
- Kunci ukuran menggunakan huruf kapital dan mengikuti daftar ukuran yang disepakati, misalnya S, M, L, XL, XXL, dan XXXL.
- Jika suatu produk tidak menggunakan variasi ukuran, `sizes` dapat bernilai `null` atau format lain yang disepakati dengan backend.
- Untuk produk yang menggunakan pembagian ukuran, jumlah seluruh ukuran harus sama dengan `quantity`.
- Informasi yang tidak ditemukan tidak boleh dikarang oleh AI. Gunakan `null` dan cantumkan field terkait pada `missing_fields`.
- `order_status` awal untuk draf adalah `draft`. Status lanjutan hanya diperbarui melalui alur OMS.
- Daftar produk dan status akhir harus divalidasi dengan pihak UMKM.

## 12. Pengujian dan Evaluasi Model

Pengujian dilakukan terhadap fungsi klasifikasi intent, ekstraksi entitas, validasi pesanan, dan alur percakapan.

### Skenario uji minimum

1. Pesan pesanan dengan informasi lengkap.
2. Pesan tanpa nama pelanggan.
3. Pesan tanpa jumlah atau jenis produk.
4. Pesan tanpa rincian ukuran.
5. Jumlah total berbeda dari penjumlahan rincian ukuran.
6. Variasi penulisan angka dan ukuran.
7. Variasi format tanggal dan tanggal ambigu.
8. Pesan pertanyaan harga, bonus, dan FAQ.
9. Pesan di luar konteks usaha.
10. Perintah pembatalan dengan kata `batal`.

### Evaluasi klasifikasi intent

Model baseline yang direncanakan adalah TF-IDF + Logistic Regression. Sesuai kebutuhan evaluasi capstone, hasilnya perlu dibandingkan dengan setidaknya satu model atau konfigurasi lain menggunakan data uji dan metrik yang sama.

| Model/konfigurasi | Accuracy | Macro Precision | Macro Recall | Macro F1 | Status |
|---|---:|---:|---:|---:|---|
| TF-IDF + Logistic Regression | TBD | TBD | TBD | TBD | Baseline |
| Model/konfigurasi pembanding | TBD | TBD | TBD | TBD | Belum diuji |

**Jangan mengisi angka evaluasi sebelum eksperimen benar-benar dijalankan.** Catat pembagian data, preprocessing, parameter, hasil pengujian, dan alasan pemilihan model di bagian ini atau dokumen evaluasi terpisah.

Untuk ekstraksi entitas, laporkan hasil pengujian parser/NER secara terpisah dari metrik klasifikasi intent. Lulusnya parser pada contoh uji tidak otomatis berarti semua variasi pesan pelanggan dapat dikenali.

## 13. Batasan Prototipe

- Chatbot menghasilkan draf, bukan pesanan final. Pengelola wajib memeriksa hasilnya.
- Chatbot berjalan melalui simulator web dan tidak terhubung ke WhatsApp Business API produksi.
- Pengembangan dan pengujian menggunakan data sintetis.
- Harga dan bonus yang ditampilkan merupakan data contoh sampai dikonfirmasi oleh UMKM.
- Kinerja model intent dipengaruhi jumlah dan variasi data latih. Pesan yang sangat berbeda dari data pelatihan dapat salah dikenali.
- Ekstraksi berbasis pola hanya mengenali format yang telah ditangani dan dapat gagal pada kalimat yang sangat bebas atau ambigu.
- Jika sesi disimpan hanya di memori, riwayat sesi dapat hilang ketika server dimulai ulang.
- Hasil pengujian merupakan validasi fungsional prototipe, bukan bukti dampak bisnis nyata.

## 14. Pembagian Tanggung Jawab Tim

| Divisi/anggota | Tanggung jawab utama |
|---|---|
| AE — Muhammad Rafif Asa Akbar Mas Viyan Sugiyanto | Eksplorasi/pengembangan NLP, klasifikasi intent, ekstraksi entitas, dan evaluasi model sesuai pembagian tugas AE. |
| AE — Doohan Hadinata Tedja | Eksplorasi framework chatbot, alur percakapan, FastAPI/webhook, dan koordinasi integrasi AI sesuai pembagian tugas AE. |
| DS — Fauziah Roikhana Wardah | Penyiapan data sintetis, data cleaning/preprocessing yang menjadi bagian DS, anotasi/skema data, serta dukungan pengujian. |
| DS — Aida Zahira | Analitik dan visualisasi data serta dokumentasi hasil analisis. |
| FS — Afta Wildana Zakcy | Backend OMS, database, dan endpoint penyimpanan draf pesanan. |
| FS — Nabil Fajar Ilham | Desain dan implementasi frontend, termasuk simulator chatbot dan tampilan draf. |

Pembagian di atas mengikuti rancangan tugas awal dan dapat diperbarui berdasarkan kesepakatan tim.

## 15. Keamanan dan Privasi

- Gunakan data sintetis untuk pengembangan, pengujian, dan demonstrasi.
- Jangan menambahkan password, token, API key, atau credential ke repository.
- Simpan konfigurasi sensitif pada environment variable dan sediakan `.env.example` tanpa nilai rahasia apabila diperlukan.
- Jangan memasukkan data pribadi pelanggan ke dataset, log, screenshot, atau video demo tanpa izin yang sesuai.
- Batasi penyimpanan pesan mentah (`raw_message`) hanya jika benar-benar diperlukan dan telah disepakati tim.

## 16. Status Pengembangan

Perbarui checklist berikut sesuai kondisi repository. Jangan menandai fitur selesai sebelum sudah berjalan dan diuji.

- [ ] Struktur repository dan dokumentasi awal tersedia.
- [ ] Kontrak JSON chatbot disepakati AE, FS, dan DS.
- [ ] Dataset sintetis dan label intent tersedia.
- [ ] Preprocessing dan baseline model selesai.
- [ ] Minimal dua model/konfigurasi dibandingkan.
- [ ] Ekstraksi entitas dan validasi pesanan selesai.
- [ ] Endpoint `POST /chat` berjalan secara lokal.
- [ ] Simulator frontend berhasil memanggil endpoint chatbot.
- [ ] Alur pemeriksaan draf oleh pengelola berjalan.
- [ ] Integrasi penyimpanan draf dengan backend OMS diuji.
- [ ] Dokumentasi, pengujian, dan batasan prototipe diperbarui.

## 17. Lisensi dan Penggunaan

Proyek ini dikembangkan sebagai bagian dari kegiatan pembelajaran Dicoding ASAH 2026. Ketentuan penggunaan dan distribusi kode mengikuti kesepakatan tim serta ketentuan program. Tambahkan file lisensi apabila tim telah menentukan lisensi repository.

---

**Catatan pemeliharaan:** README ini merupakan dokumentasi awal. Perbarui bagian teknologi, struktur folder, instruksi instalasi, endpoint, contoh response, metrik evaluasi, dan status pengembangan agar selalu sesuai dengan implementasi aktual.
