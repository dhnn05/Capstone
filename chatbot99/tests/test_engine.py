import json

import pytest

import engine


@pytest.fixture(autouse=True)
def bersih(tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "DRAFTS_PATH", tmp_path / "drafts.jsonl")
    monkeypatch.setattr(engine, "UNLABELED_PATH", tmp_path / "unlabeled.csv")
    engine.SESSIONS.clear()


def kirim(sid, text):
    return engine.handle(sid, text)


def test_alur_pesanan_sampai_setuju(tmp_path):
    r = kirim("a", "mau pesan kaos")
    assert r["state"] == "mengumpulkan_data" and r["missing_fields"][0] == "material_code"
    r = kirim("a", "combed")
    assert r["missing_fields"][0] == "sizes"
    r = kirim("a", "S 10, M 20, L 15, XL 5")
    assert r["draft"]["items"][0]["quantity"] == 50
    r = kirim("a", "20 Desember 2099")
    assert r["missing_fields"] == ["customer_name"]
    r = kirim("a", "Panitia PKKMB")
    assert r["ready_to_submit"] is True and "Ringkasan pesanan" in r["reply"]
    r = kirim("a", "setuju")
    assert r["state"] == "selesai" and r["order_code"].startswith("DRF-")
    saved = [json.loads(x) for x in open(tmp_path / "drafts.jsonl", encoding="utf8")]
    assert saved[0]["items"][0]["sizes"] == {"S": 10, "M": 20, "L": 15, "XL": 5}
    assert saved[0]["deadline"] == "20991220" and saved[0]["status"] == "draft"


def test_sekali_kirim_format_lengkap():
    r = kirim("b", "Nama: Budi\nProduk: PDH\nBahan: nagata\nUkuran: M 10, L 10, XXXXL 2\nTenggat: 20 Desember 2099")
    assert r["ready_to_submit"] is True
    assert r["draft"]["items"][0]["quantity"] == 22


def test_total_ukuran_tidak_cocok():
    r = kirim("c", "Nama: Budi\nProduk: kaos\nBahan: combed\nJumlah: 50\nUkuran: S 10, M 20\nTenggat: 20 Desember 2099")
    assert r["ready_to_submit"] is False
    assert "tidak sama" in r["reply"]


def test_id_card_custom():
    r = kirim("d", "pesan id card 100 pcs")
    assert r["missing_fields"][0] == "custom_spec"
    r = kirim("d", "ukuran 9 x 6")
    r = kirim("d", "25 Desember 2099")
    r = kirim("d", "BEM Fakultas")
    assert r["ready_to_submit"] is True
    item = r["draft"]["items"][0]
    assert item["size_mode"] == "custom" and item["sizes"] is None
    assert item["custom_spec"] == {"width_cm": 9.0, "height_cm": 6.0}


def test_faq_di_tengah_pesanan_tidak_menghapus_draf():
    kirim("e", "mau pesan kaos")
    r = kirim("e", "dp nya berapa")
    assert r["intent"] == "tanya_dp" and "60%" in r["reply"]
    assert r["draft"]["items"][0]["product_code"] == "KAOS"
    assert r["state"] == "mengumpulkan_data"


def test_faq_dasar():
    assert "60%" in kirim("f", "minimal dp berapa persen")["reply"]
    assert "Cotton Combed" in kirim("f", "bahan kaos apa saja")["reply"]
    assert "lebar" in kirim("f", "ukuran kaos apa saja")["reply"]
    assert "admin" in kirim("f", "harga kaos berapa")["reply"]
    assert kirim("f", "harga kaos berapa")["state"] is None


def test_batal():
    kirim("g", "mau pesan kaos")
    r = kirim("g", "batal")
    assert r["state"] is None and r["draft"] is None


def test_ubah_setelah_ringkasan():
    kirim("h", "Nama: Budi\nProduk: kaos\nBahan: combed\nUkuran: S 10\nTenggat: 20 Desember 2099")
    r = kirim("h", "ubah")
    assert r["state"] == "mengumpulkan_data"
    r = kirim("h", "tenggat: 25 Desember 2099")
    assert r["ready_to_submit"] is True and "25 Desember 2099" in r["reply"]


def test_di_luar_topik():
    r = kirim("i", "siapa presiden indonesia")
    assert r["state"] is None and r["draft"] is None


def test_peringatan_tampil_di_balasan():
    kirim("j", "mau pesan kaos")
    kirim("j", "combed")
    r = kirim("j", "S 10, XS 5")
    assert "XS tidak tersedia" in r["reply"]
    assert r["draft"]["items"][0]["sizes"] == {"S": 10}


def test_tanggal_lewat_dijelaskan():
    kirim("k", "pesan lanyard")
    kirim("k", "100")
    r = kirim("k", "1 januari 2020")
    assert "sudah lewat" in r["reply"] and r["missing_fields"][0] == "deadline"


def test_terima_kasih():
    assert "Sama-sama" in kirim("l", "terima kasih")["reply"]


# ---- kasus dari uji coba nyata (tangkapan layar) ----
def test_pertanyaan_rekomendasi_tidak_mengisi_bahan():
    kirim("m", "mau pesan kaos kak")
    r = kirim("m", "ada kaos apa aja yang paling direkomendasikan")
    assert r["intent"] == "tanya_rekomendasi"
    assert r["draft"]["items"][0]["material_code"] is None      # bahan tidak boleh terisi sendiri
    assert r["missing_fields"][0] == "material_code"
    assert "Cotton Combed" in r["reply"] and "Lanjut ke pesanan" in r["reply"]


def test_paling_laris_dijawab_jujur():
    kirim("n", "mau pesan kaos kak")
    r = kirim("n", "kaos paling laris apa ya kak?")
    assert r["intent"] == "tanya_terlaris"
    assert "belum punya data" in r["reply"]
    assert r["missing_fields"][0] == "material_code"


def test_tanya_produk_lain():
    kirim("o", "mau pesan kaos kak")
    r = kirim("o", "selain kaos ada jual apa")
    assert r["intent"] == "tanya_produk" and "Jersey" in r["reply"]
    assert r["missing_fields"][0] == "material_code"


def test_ukuran_tanpa_jumlah_dalam_satu_kalimat():
    kirim("p", "mau pesan kaos kak")
    kirim("p", "combed")
    r = kirim("p", "1 kaos s")
    assert r["draft"]["items"][0]["sizes"] == {"S": 1}
    assert r["draft"]["items"][0]["quantity"] == 1
    assert r["missing_fields"][0] == "deadline"


def test_ukuran_dipilih_setelah_jumlah_diketahui():
    kirim("q", "mau pesan kaos kak")
    kirim("q", "combed")
    r = kirim("q", "100 pcs")
    assert r["missing_fields"][0] == "sizes"
    r = kirim("q", "ukuran xl")
    assert "Semua 100 pcs ukuran XL?" in r["reply"]
    assert r["draft"]["items"][0]["sizes"] is None
    r = kirim("q", "ya")
    assert r["draft"]["items"][0]["sizes"] == {"XL": 100}


def test_ukuran_dulu_jumlah_menyusul():
    kirim("r", "mau pesan kaos kak")
    kirim("r", "belum tahu")
    r = kirim("r", "ukuran m")
    assert r["missing_fields"][0] == "quantity" and "ukuran M" in r["reply"]
    r = kirim("r", "25")
    assert r["draft"]["items"][0]["sizes"] == {"M": 25}


def test_belum_tahu_tetap_berfungsi():
    kirim("s", "mau pesan kaos kak")
    r = kirim("s", "belum tahu")
    assert r["draft"]["items"][0]["material_code"] == "TBD"


def test_pesan_berkeyakinan_rendah_dicatat(tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "predict_intent", lambda text: ("lainnya", 0.2))  # tidak bergantung pada model
    kirim("t", "blablabla xyz qwerty")
    isi = (tmp_path / "unlabeled.csv").read_text(encoding="utf8")
    assert "blablabla xyz qwerty" in isi
