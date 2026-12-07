"""Pengetahuan chatbot: produk, bahan, ukuran, dan jawaban FAQ.

Semua data produk dibaca dari data/products.json supaya mudah diubah tanpa menyentuh kode.
"""
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from dialogue import WELL_BEING
from nlp import preprocess

BASE = Path(__file__).parent
_DATA = json.loads((BASE / "data" / "products.json").read_text(encoding="utf8"))

PRODUCTS: List[dict] = _DATA["products"]
SIZE_CHARTS: Dict[str, dict] = _DATA["size_charts"]
SIZE_ALIASES: Dict[str, str] = _DATA["size_aliases"]
ID_CARD_DEFAULT = _DATA["id_card_default"]
STORE = _DATA["store"]
DEPOSIT_PERCENT = STORE["minimum_deposit_percent"]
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


def material_options(text: str, product: dict) -> List[dict]:
    low = text.lower()
    exact = [m for m in product["materials"] if any(re.search(_alias_regex(a), low) for a in m["aliases"])]
    if exact:
        return exact
    words = set(re.findall(r"\b[a-z]{4,}\b", low))
    return [m for m in product["materials"] if words.intersection(m["name"].lower().split())]


def materials_for_other_products(text: str, current_code: str) -> str:
    options = []
    for product in PRODUCTS:
        if product["code"] != current_code:
            materials = material_options(text, product)
            if materials:
                names = ", ".join(m["name"] for m in materials)
                options.append(f"{product['name']} ({names})")
    return ", ".join(options)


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
        if n <= 0:
            warnings.append("Jumlah untuk ukuran %s harus lebih dari nol." % s)
        elif s in allowed:
            ok[s] = n
        else:
            warnings.append("Ukuran %s tidak tersedia untuk %s (tersedia: %s)." % (s, product["name"], ", ".join(allowed)))
    return ok, warnings


def sizes_text(sizes: Optional[Dict[str, int]]) -> str:
    return ", ".join("%s %d" % (k, v) for k, v in sizes.items()) if sizes else "-"


# ---------- Jawaban FAQ ----------
FAQ_INTENTS = {
    "tanya_bahan", "tanya_ukuran", "tanya_cara_order", "tanya_dp", "tanya_harga", "tanya_rekomendasi",
    "tanya_produk", "tanya_terlaris", "tanya_minimum", "tanya_pengerjaan", "tanya_desain", "tanya_pengiriman",
    "tanya_admin",
}

CARA_ORDER = (
    "Alur order:\n"
    "1. Isi data pesanan di chatbot dan cek ringkasannya. Setelah Setuju, kamu mendapat kode pesanan.\n"
    "2. Hubungi admin lewat WhatsApp untuk membahas desain, harga, dan jadwal.\n"
    f"3. Bayar uang muka (DP) minimal {DEPOSIT_PERCENT}% sesuai instruksi admin.\n"
    "4. Admin menyiapkan desain. Kamu memeriksa dan menyetujuinya sebelum produksi.\n"
    "5. Setelah barang jadi, lakukan pelunasan dan konfirmasi jadwal pengambilan dengan admin.\n"
    "Mau mulai? Ketik \"pesan\" dan saya bantu buat draf pesanannya."
)

DP = (
    f"Uang muka (DP) minimal {DEPOSIT_PERCENT}%, dibayar setelah konsultasi dan harga ditetapkan admin. "
    "Produksi dimulai setelah desain di-ACC. Pelunasan dilakukan setelah barang jadi, "
    "dan barang diambil atau dikirim setelah lunas."
)

HARGA = STORE["price_note"]

SAPAAN = (
    "Halo! Saya asisten pemesanan Konveksi 99. Saya bisa membantu:\n"
    "- membuat draf pesanan (ketik \"pesan\")\n"
    "- info bahan, ukuran, cara order, dan DP\n"
    "Silakan tanya atau ketik \"pesan\" untuk mulai."
)

TIDAK_PAHAM = "Maaf, saya kurang paham. Coba tanyakan soal bahan, ukuran, cara order, DP, atau ketik \"pesan\" untuk membuat pesanan."


def referenced_product(text: str, product_code: Optional[str] = None) -> Optional[dict]:
    explicit, _ = find_product(text)
    return explicit or get_product(product_code)


def answer_bahan(text: str, product_code: Optional[str] = None) -> str:
    p = referenced_product(text, product_code)
    if p:
        if not p["materials"]:
            return "%s tidak memakai pilihan bahan khusus." % p["name"]
        matches = material_options(text, p)
        if len(matches) > 1:
            return f"Untuk {p['name']}, maksudmu {' atau '.join(m['name'] for m in matches)}?"
        if matches:
            selected = matches[0]
            detail = selected.get("detail")
            if detail:
                return f"{selected['name']} untuk {p['name']}. {detail}"
            return f"{selected['name']} tersedia untuk {p['name']}. Admin bisa membantu mengonfirmasi karakter kain dan kecocokannya dengan kebutuhanmu."
        return "Bahan %s: %s." % (p["name"], ", ".join(m["name"] for m in p["materials"]))
    lines = ["Bahan per produk:"]
    for p in PRODUCTS:
        if p["materials"]:
            lines.append("- %s: %s" % (p["name"], ", ".join(m["name"] for m in p["materials"])))
    return "\n".join(lines)


def answer_ukuran(text: str, product_code: Optional[str] = None) -> str:
    p = referenced_product(text, product_code)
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
    biggest = re.search(r"\b(?:paling besar|terbesar|max(?:imal)?|sampai (?:ukuran )?apa)\b", preprocess(text))
    if chart:
        token = r"(xxxxl|xxxl|xxl|xl|4xl|3xl|2xl|xs|s|m|l)"
        size = re.search(rf"\b(?:ukuran\w*|size\w*|kalau|kalo)\s+{token}\b", text, re.I)
        if not size:
            size = re.search(rf"\b{token}\b\s+(?:lebar\w*|panjang\w*|berapa)\b", text, re.I)
        selected = p["allowed_sizes"][-1] if biggest and p["allowed_sizes"] else normalize_size(size[1]) if size else None
        note = "" if p["sizes_confirmed"] else " Tabel ini sementara dan perlu dikonfirmasi admin."
        if selected and selected in chart["baris"]:
            width, length = chart["baris"][selected]
            if biggest:
                return f"Ukuran terbesar {p['name']} adalah {selected}, lebar {width} cm dan panjang {length} cm. Toleransi sekitar 1–2 cm." + note
            return f"{p['name']} ukuran {selected}, lebar {width} cm dan panjang {length} cm. Toleransi sekitar 1–2 cm." + note
        if selected:
            return f"Ukuran {selected} belum tercantum di tabel {p['name']}. Pilihan di tabel: {', '.join(chart['baris'])}." + note
        rows = ["%s: lebar %d cm, panjang %d cm" % (s, v[0], v[1]) for s, v in chart["baris"].items()]
        prefix = f"Ukuran mengikuti produk {p['name']}.\n" if material_options(text, p) else ""
        return prefix + "Ukuran %s:\n%s\nToleransi ukuran sekitar 1-2 cm.%s" % (p["name"], "\n".join(rows), note)
    if biggest and p["allowed_sizes"]:
        return f"Ukuran terbesar yang tercantum untuk {p['name']} adalah {p['allowed_sizes'][-1]}. Admin perlu mengonfirmasi ukuran dan dimensinya."
    return "Ukuran %s yang tersedia: %s. (Tabel ukuran lengkap belum ada, admin akan mengonfirmasi.)" % (p["name"], ", ".join(p["allowed_sizes"]))


def answer_produk(text: str) -> str:
    excluded = set()
    if re.search(r"\bselain\b", text, re.I):
        first, others = find_product(text)
        if first:
            excluded = {first["name"], *others}
    names = [p["name"] for p in PRODUCTS if p["name"] not in excluded]
    if not names:
        return "Produk yang kamu sebutkan sudah mencakup katalog kami."
    return "Produk lain di katalog: " + ", ".join(names) + "." if excluded else "Produk yang bisa dipesan: " + ", ".join(names) + "."


def answer_rekomendasi(text: str, product_code: Optional[str] = None) -> str:
    p = referenced_product(text, product_code)
    if not p:
        return "Produk apa yang ingin kamu pilih, dan akan dipakai untuk kegiatan apa?"
    material = find_material(text, p)
    if material and material.get("detail"):
        return f"{material['name']} untuk {p['name']}: {material['detail']}"
    details = [f"{m['name']}: {m['detail']}" for m in p["materials"] if m.get("detail")]
    if details and not material:
        return f"Pertimbangan bahan {p['name']}: " + " | ".join(details)
    choices = f"Pilihan bahan {p['name']}: {', '.join(m['name'] for m in p['materials'])}. " if p["materials"] else ""
    return (choices + "Nyaman atau tidak tergantung pemakaian. Mau dipakai untuk kegiatan apa, Kak? "
            "Saya bisa bantu mencatat kebutuhanmu untuk dikonsultasikan ke admin.")


def answer_terlaris(text: str, product_code: Optional[str] = None) -> str:
    p = referenced_product(text, product_code)
    sales = STORE.get("sales_summary", {}).get(p["code"] if p else "all", {})
    if sales.get("name") and sales.get("period"):
        return f"Yang paling banyak dipesan pada periode {sales['period']} adalah {sales['name']}."
    choices = f" Pilihan bahan {p['name']}: {', '.join(m['name'] for m in p['materials'])}." if p and p["materials"] else ""
    return "Saya belum punya data penjualan untuk menyebut pilihan terlaris." + choices


def lainnya_reply(text: str) -> str:
    if WELL_BEING.fullmatch(preprocess(text)):
        return "Baik, terima kasih sudah tanya, Kak! Lagi cari produk untuk acara atau mau cek katalog dulu?"
    if re.search(r"terima kasih|makasih|thanks|thx|terimakasih", text.lower()):
        return "Sama-sama! Kalau ada yang ingin ditanyakan atau dipesan, tinggal ketik ya."
    if re.fullmatch(r"(?:halo|hai)(?:\s+(?:kak|admin))?", preprocess(text)):
        return "Halo, Kak! Mau tanya produk atau mulai pesan?"
    return SAPAAN


def answer_harga(text: str, product_code: Optional[str]) -> str:
    norm = preprocess(text)
    p = referenced_product(text, product_code)
    ranking = re.search(r"\b(?:ter|paling )(mahal|murah)\b", norm)
    if ranking:
        if p and re.search(r"\bbahan\w*\b", norm):
            return f"Katalog belum memuat harga masing-masing bahan {p['name']}, jadi urutan harganya perlu dicek ke admin. {HARGA}"
        return f"Katalog belum memuat daftar harga untuk menentukan pilihan ter{ranking[1]}. {HARGA}"
    if p and re.search(r"\b(?:masing masing|tiap bahan|per bahan)\b", norm):
        return f"Harga per bahan {p['name']} belum tercantum di katalog. Untuk membandingkan pilihan, admin perlu tahu jumlah dan desainnya."
    return HARGA


def answer_pay_now(order_code: Optional[str]) -> str:
    opening = f"Draf {order_code} sudah tercatat. " if order_code else ""
    return (opening + "Pembayaran bisa dilakukan setelah admin mengonfirmasi harga dan memberikan instruksi pembayaran. "
            f"Setelah itu, kamu bisa bayar DP minimal {DEPOSIT_PERCENT}%.")


def faq_answer(intent: str, text: str, product_code: Optional[str] = None) -> str:
    if intent == "tanya_bahan":
        return answer_bahan(text, product_code)
    if intent == "tanya_ukuran":
        return answer_ukuran(text, product_code)
    if intent == "tanya_cara_order":
        return CARA_ORDER
    if intent == "tanya_dp":
        if re.search(r"\b(?:kenapa|mengapa|kok|alasan)\b", preprocess(text)):
            return (f"Ketentuan Konveksi 99 menetapkan DP minimal {DEPOSIT_PERCENT}% setelah harga disepakati. "
                    "Katalog belum menjelaskan alasan di balik persentase itu. Admin bisa menjelaskan ketentuannya saat konsultasi.")
        return DP
    if intent == "tanya_harga":
        return answer_harga(text, product_code)
    if intent == "tanya_produk":
        return answer_produk(text)
    if intent == "tanya_rekomendasi":
        return answer_rekomendasi(text, product_code)
    if intent == "tanya_terlaris":
        return answer_terlaris(text, product_code)
    if intent in ("tanya_minimum", "tanya_pengerjaan"):
        p = referenced_product(text, product_code)
        key = "minimum_order_note" if intent == "tanya_minimum" else "lead_time_note"
        note = (p and p.get(key)) or STORE.get(key)
        if note:
            return note
        subject = "minimal jumlah pesanan" if intent == "tanya_minimum" else "perkiraan waktu pengerjaan"
        product = f" untuk {p['name']}" if p else ""
        return f"Admin perlu mengonfirmasi {subject}{product}. Sebutkan produk, jumlah, dan kapan dibutuhkan saat konsultasi."
    if intent == "tanya_desain":
        return ("Kamu bisa mengirim file, logo, atau referensi desain langsung ke admin lewat WhatsApp. "
                + STORE["design_note"] + " Admin akan mengonfirmasi format file.")
    if intent == "tanya_admin":
        return "Gunakan tombol WhatsApp untuk berbicara langsung dengan admin Konveksi 99."
    if intent == "tanya_pengiriman":
        return STORE["shipping_note"] + " Admin bisa mengonfirmasi opsi pengiriman dan ongkir berdasarkan tujuan."
    return SAPAAN
