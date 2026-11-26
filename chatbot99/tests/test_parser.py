from datetime import date

import knowledge as kb
import order_parser as op


def test_format_terstruktur_lengkap():
    found, warns = op.parse_message(
        "Nama: Budi\nProduk: kaos\nBahan: combed\nUkuran: S 10, M 20, L 15, XL 5\nTenggat: 20 Desember 2099")
    assert found["customer_name"] == "Budi"
    assert found["product_code"] == "KAOS"
    assert found["material_code"] == "COTTON_COMBED"
    assert found["sizes"] == {"S": 10, "M": 20, "L": 15, "XL": 5}
    assert found["deadline"] == "20991220"
    assert warns == []


def test_format_tanggal():
    assert op.parse_date("20/12/2099")[0] == "20991220"
    assert op.parse_date("20991220")[0] == "20991220"
    assert op.parse_date("tenggat 5 januari 2099")[0] == "20990105"


def test_tanggal_sudah_lewat_ditolak():
    d, warn = op.parse_date("1 januari 2020", today=date(2026, 11, 19))
    assert d is None and "lewat" in warn


def test_alias_ukuran():
    assert op.parse_sizes("3xl 5, 2xl 4") == {"XXXL": 5, "XXL": 4}


def test_ukuran_tidak_tersedia_dibuang():
    kaos = kb.get_product("KAOS")
    ok, warns = kb.validate_sizes(kaos, {"XS": 3, "M": 5})
    assert ok == {"M": 5} and len(warns) == 1
    jersey = kb.get_product("JERSEY")
    assert kb.validate_sizes(jersey, {"XS": 3})[0] == {"XS": 3}


def test_ukuran_custom_id_card():
    found, _ = op.parse_message("pesan id card 100 pcs ukuran 8,6 x 5,4 cm")
    assert found["product_code"] == "ID_CARD"
    assert found["quantity"] == 100
    assert found["custom_spec"] == {"width_cm": 8.6, "height_cm": 5.4}


def test_ukuran_custom_bebas_nilai():
    found, warns = op.parse_message("id card ukuran 12 x 7", current_product="ID_CARD")
    assert found["custom_spec"] == {"width_cm": 12.0, "height_cm": 7.0}


def test_nama_dari_jawaban_singkat():
    found, _ = op.parse_message("Panitia PKKMB FIKK", asking="customer_name")
    assert found == {"customer_name": "Panitia PKKMB FIKK"}
