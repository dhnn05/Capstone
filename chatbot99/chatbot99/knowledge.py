"""Pengetahuan chatbot: produk, bahan, ukuran, dan jawaban FAQ.

Semua data produk dibaca dari data/products.json supaya mudah diubah tanpa menyentuh kode.
"""
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

BASE = Path(__file__).parent
_DATA = json.loads((BASE / "data" / "products.json").read_text(encoding="utf8"))

PRODUCTS: List[dict] = _DATA["products"]
SIZE_CHARTS: Dict[str, dict] = _DATA["size_charts"]
SIZE_ALIASES: Dict[str, str] = _DATA["size_aliases"]
ID_CARD_DEFAULT = _DATA["id_card_default"]
GENERIC_SIZES = ["XS", "S", "M", "L", "XL", "XXL", "XXXL", "XXXXL"]
_BY_CODE = {p["code"]: p for p in PRODUCTS}


def get_product(code: Optional[str]) -> Optional[dict]:
    return _BY_CODE.get(code) if code else None


def _alias_regex(alias: str) -> str:
    return r"\b" + re.escape(alias).replace(r"\ ", r"[\s\-]?") + r"\b"


def all_alias_pattern() -> str:
    aliases = sorted({a for p in PRODUCTS for a in p["aliases"]}, key=len, reverse=True)
    return "|".join(_alias_regex(a) for a in aliases)


def find_product(text: str) -> Tuple[Optional[dict], List[str]]:
    """Cari produk yang disebut di teks. Mengembalikan (produk_pertama, nama_produk_lain)."""
    low = text.lower()
    hits = []  # (posisi, produk)
    for p in PRODUCTS:
        for a in p["aliases"]:
            m = re.search(_alias_regex(a), low)
            if m:
                hits.append((m.start(), p))
                break
    if not hits:
        return None, []
    hits.sort(key=lambda h: h[0])
    first = hits[0][1]
    others = [h[1]["name"] for h in hits[1:] if h[1]["code"] != first["code"]]
    return first, others


def find_material(text: str, product: dict) -> Optional[dict]:
    low = text.lower()
    best = None  # (panjang alias, bahan) -> utamakan alias yang paling panjang
    for m in product["materials"]:
        for a in m["aliases"]:
            if re.search(_alias_regex(a), low):
                if best is None or len(a) > best[0]:
                    best = (len(a), m)
    return best[1] if best else None


def material_name(product: Optional[dict], code: Optional[str]) -> Optional[str]:
    if not code:
        return None
    if code == "TBD":
        return "dibantu admin"
    if product:
        for m in product["materials"]:
            if m["code"] == code:
                return m["name"]
    return code


def normalize_size(token: str) -> str:
    t = token.upper()
    return SIZE_ALIASES.get(t, t)


def validate_sizes(product: Optional[dict], sizes: Dict[str, int]) -> Tuple[Dict[str, int], List[str]]:
    """Buang ukuran yang tidak tersedia untuk produk dan kembalikan peringatannya."""
    if not product:
        return sizes, []
    allowed = product["allowed_sizes"]
    ok, warnings = {}, []
    for s, n in sizes.items():
        if s in allowed:
            ok[s] = n
        else:
            warnings.append("Ukuran %s tidak tersedia untuk %s (tersedia: %s)." % (s, product["name"], ", ".join(allowed)))
    return ok, warnings


def sizes_text(sizes: Optional[Dict[str, int]]) -> str:
    return ", ".join("%s %d" % (k, v) for k, v in sizes.items()) if sizes else "-"


# ---------- Jawaban FAQ ----------
FAQ_INTENTS = {"tanya_bahan", "tanya_ukuran", "tanya_cara_order", "tanya_dp", "tanya_harga", "tanya_rekomendasi", "tanya_produk"}

CARA_ORDER = (
    "Alur order:\n"
    "1. Konsultasi produk dengan admin (kain, jumlah, desain, pembayaran, waktu pengerjaan).\n"
    "2. Bayar uang muka (DP) minimal 60%. Harga ditetapkan setelah konsultasi.\n"
    "3. Admin membuat nota dan order report (gambar, data ukuran, dan kain yang dipakai).\n"
    "4. Kamu memeriksa dan menyetujui (ACC) desain.\n"
    "5. Produksi dimulai setelah desain di-ACC.\n"
    "6. Setelah barang jadi, pelunasan dilakukan, lalu barang diambil atau dikirim.\n"
    "Mau mulai? Ketik \"pesan\" dan saya bantu buat draf pesanannya."
)

DP = (
    "Uang muka (DP) minimal 60%, dibayar setelah konsultasi dan harga ditetapkan admin. "
    "Produksi dimulai setelah desain di-ACC. Pelunasan dilakukan setelah barang jadi, "
    "dan barang diambil atau dikirim setelah lunas."
)

HARGA = (
    "Harga belum bisa saya pastikan di sini, karena ditetapkan admin setelah konsultasi "
    "(bahan, jumlah, dan desain ikut menentukan). Harga dan waktu pengerjaan juga masih bisa dinegosiasikan. "
    "Saya bisa mencatat pesananmu dulu sebagai draf, lalu admin menghubungi dengan penawaran. Mau mulai? Ketik \"pesan\"."
)

SAPAAN = (
    "Halo! Saya asisten pemesanan Konveksi 99. Saya bisa membantu:\n"
    "- membuat draf pesanan (ketik \"pesan\")\n"
    "- info bahan, ukuran, cara order, dan DP\n"
    "Silakan tanya atau ketik \"pesan\" untuk mulai."
)

TIDAK_PAHAM = "Maaf, saya kurang paham. Coba tanyakan soal bahan, ukuran, cara order, DP, atau ketik \"pesan\" untuk membuat pesanan."


def answer_bahan(text: str) -> str:
    p, _ = find_product(text)
    if p:
        if not p["materials"]:
            return "%s tidak memakai pilihan bahan khusus." % p["name"]
        return "Bahan %s: %s." % (p["name"], ", ".join(m["name"] for m in p["materials"]))
    lines = ["Bahan per produk:"]
    for p in PRODUCTS:
        if p["materials"]:
            lines.append("- %s: %s" % (p["name"], ", ".join(m["name"] for m in p["materials"])))
    return "\n".join(lines)


def answer_ukuran(text: str) -> str:
    p, _ = find_product(text)
    if p is None:
        return ("Ukuran tersedia untuk kaos, jersey, dan kemeja/PDH. Sebutkan produknya, misalnya "
                "\"ukuran kaos\", dan saya tampilkan tabelnya. ID card dan lanyard memakai ukuran khusus.")
    if p["code"] == "ID_CARD":
        d = ID_CARD_DEFAULT
        w = ("%.1f" % d["width_cm"]).replace(".", ",")
        h = ("%.1f" % d["height_cm"]).replace(".", ",")
        return ("ID card bisa dibuat dengan ukuran custom. Ukuran standar finishing %s x %s cm "
                "(desain 8,8 x 5,6 cm). Beri jarak aman dari tepi desain: 0,2 cm atau lebih." % (w, h))
    if p["code"] == "LANYARD":
        return "Lanyard: total panjang desain 95 x 2,4 cm, area tampak depan 85 x 2,4 cm, lipatan kanan dan kiri masing-masing 5 cm."
    chart = SIZE_CHARTS.get(p["size_chart"]) if p["size_chart"] else None
    if chart:
        rows = ["%s: lebar %d cm, panjang %d cm" % (s, v[0], v[1]) for s, v in chart["baris"].items()]
        note = "" if p["sizes_confirmed"] else "\n(Tabel ini sementara, belum dikonfirmasi untuk produk ini.)"
        return "Ukuran %s:\n%s\nToleransi ukuran sekitar 1-2 cm.%s" % (p["name"], "\n".join(rows), note)
    return "Ukuran %s yang tersedia: %s. (Tabel ukuran lengkap belum ada, admin akan mengonfirmasi.)" % (p["name"], ", ".join(p["allowed_sizes"]))


def answer_produk() -> str:
    return ("Produk yang bisa dipesan: %s. Sebutkan nama produknya untuk melihat bahan dan ukuran, "
            "atau ketik \"pesan\" untuk membuat pesanan." % ", ".join(p["name"] for p in PRODUCTS))


def answer_rekomendasi(text: str) -> str:
    p, _ = find_product(text)
    out = ("Saya belum punya data produk terlaris atau penilaian pelanggan, jadi tidak bisa menyebut mana yang "
           "paling laris atau terbaik. ")
    if p and p["materials"]:
        out += "Pilihan bahan %s: %s. " % (p["name"], ", ".join(m["name"] for m in p["materials"]))
    out += ("Admin bisa memberi rekomendasi sesuai kebutuhan, jumlah, dan anggaranmu saat konsultasi. "
            "Saat membuat pesanan, ketik \"belum tahu\" pada pilihan bahan dan admin akan membantu memilih.")
    return out


def lainnya_reply(text: str) -> str:
    if re.search(r"terima kasih|makasih|thanks|thx|terimakasih", text.lower()):
        return "Sama-sama! Kalau ada yang ingin ditanyakan atau dipesan, tinggal ketik ya."
    return SAPAAN


def faq_answer(intent: str, text: str) -> str:
    if intent == "tanya_bahan":
        return answer_bahan(text)
    if intent == "tanya_ukuran":
        return answer_ukuran(text)
    if intent == "tanya_cara_order":
        return CARA_ORDER
    if intent == "tanya_dp":
        return DP
    if intent == "tanya_harga":
        return HARGA
    if intent == "tanya_produk":
        return answer_produk()
    if intent == "tanya_rekomendasi":
        return answer_rekomendasi(text)
    return SAPAAN
