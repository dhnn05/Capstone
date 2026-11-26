"""Mengambil data pesanan dari teks bebas pelanggan memakai aturan (regex).

Fungsi utama: parse_message(teks, ...) -> (data_yang_ditemukan, daftar_peringatan)
"""
import re
from datetime import date
from typing import Dict, List, Optional, Tuple

import knowledge as kb

MONTHS = {
    "januari": 1, "jan": 1, "februari": 2, "feb": 2, "maret": 3, "mar": 3, "april": 4, "apr": 4,
    "mei": 5, "juni": 6, "jun": 6, "juli": 7, "jul": 7, "agustus": 8, "agu": 8, "agt": 8,
    "september": 9, "sept": 9, "sep": 9, "oktober": 10, "okt": 10, "november": 11, "nov": 11,
    "desember": 12, "des": 12,
}
KEYS = "nama|produk|bahan|jumlah|ukuran|tenggat|deadline|catatan"
SIZE_TOKEN = "xxxxl|xxxl|xxl|xl|4xl|3xl|2xl|xs|s|m|l"
MONTH_ALT = "|".join(sorted(MONTHS, key=len, reverse=True))
FIELD_END = rf"(?=\s+\b(?:{KEYS})\s*[:=]|[\n;]|$)"
ALL_FIELDS = re.compile(rf"\b(?:{KEYS})\s*[:=]\s*(.+?){FIELD_END}", re.I)


def field(text: str, *names: str) -> Optional[str]:
    """Ambil isi dari baris berformat 'Nama: Budi' (berhenti di baris baru atau kunci berikutnya)."""
    pat = rf"\b(?:{'|'.join(names)})\s*[:=]\s*(.+?){FIELD_END}"
    m = re.search(pat, text, re.I)
    return m.group(1).strip() if m else None


def _mk(y: int, m: int, d: int) -> Optional[date]:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def parse_date(text: str, today: Optional[date] = None) -> Tuple[Optional[str], Optional[str]]:
    """Mengembalikan (tanggal 'yyyymmdd' atau None, peringatan atau None)."""
    today = today or date.today()
    low = text.lower()
    d = None
    m = re.search(r"\b(20\d{2})(\d{2})(\d{2})\b", low)
    if m:
        d = _mk(int(m[1]), int(m[2]), int(m[3]))
    if d is None:
        m = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", low)
        if m:
            d = _mk(int(m[1]), int(m[2]), int(m[3]))
    if d is None:
        m = re.search(r"\b(\d{1,2})\s*(%s)\b\.?(?:\s*(\d{4}))?" % MONTH_ALT, low)
        if m:
            year = int(m[3]) if m[3] else today.year
            d = _mk(year, MONTHS[m[2]], int(m[1]))
            if d and not m[3] and d < today:  # tanpa tahun dan sudah lewat -> tahun depan
                d = _mk(year + 1, MONTHS[m[2]], int(m[1]))
    if d is None:
        m = re.search(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4}|\d{2})\b", low)
        if m:
            year = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
            d = _mk(year, int(m[2]), int(m[1]))
    if d is None:
        return None, None
    if d < today:
        return None, "Tenggat %s sudah lewat. Mohon kirim tanggal yang akan datang." % d.strftime("%d-%m-%Y")
    return d.strftime("%Y%m%d"), None


def parse_sizes(text: str) -> Dict[str, int]:
    line = field(text, "ukuran")
    src = line or text
    found = re.findall(r"\b(%s)\b\s*[=:x\-]?\s*(\d+)\b" % SIZE_TOKEN, src, re.I)
    if not found:
        alt = re.findall(r"\b(\d+)\s*(?:pcs|pc|buah|biji)?\s*(?:ukuran|size)?\s*\b(%s)\b" % SIZE_TOKEN, src, re.I)
        if line or len(alt) >= 2:
            found = [(s, n) for n, s in alt]
    sizes: Dict[str, int] = {}
    for s, n in found:
        key = kb.normalize_size(s)
        sizes[key] = sizes.get(key, 0) + int(n)
    return sizes


def tidak_tahu(text: str) -> bool:
    """Jawaban singkat seperti 'belum tahu' atau 'terserah admin' (bukan pertanyaan)."""
    low = text.lower()
    if "?" in low or len(low.split()) > 6:
        return False
    return re.search(r"\b(belum tahu|belum tau|belum yakin|bingung|terserah|bebas|diskusi|ikut admin|dibantu admin|serah admin)\b", low) is not None


def parse_single_size(text: str, asking: Optional[str] = None) -> Optional[str]:
    """Ukuran tanpa jumlah, misalnya '1 kaos s' atau 'ukuran xl'."""
    low = text.lower().strip()
    if "?" in low or "berapa" in low:
        return None
    m = re.search(r"\b(?:ukuran|size|semua(?:nya)?|seluruhnya)\b\s*[:=]?\s*(%s)\b" % SIZE_TOKEN, low)
    if not m:
        m = re.search(r"(?:%s)\s+(?:(?:ukuran|size)\s+)?(%s)\b" % (kb.all_alias_pattern(), SIZE_TOKEN), low)
    if not m and asking == "sizes":
        m = re.fullmatch(r"\s*(%s)\s*" % SIZE_TOKEN, low)
    return kb.normalize_size(m.group(1)) if m else None


def parse_quantity(text: str) -> Optional[int]:
    val = field(text, "jumlah")
    if val:
        m = re.search(r"\d[\d.]*", val)
        if m:
            return int(m.group(0).replace(".", ""))
    m = re.search(r"\b(?:jumlah(?:nya)?|total(?:nya)?)\s+(?:(?:jadi|menjadi|ke)\s+)?(\d[\d.]*)\b", text, re.I)
    if m:
        return int(m.group(1).replace(".", ""))
    m = re.search(r"\b(\d[\d.]*)\s*(?:pcs|pc|buah|biji|potong|lembar|helai|stel|set|pasang|unit)\b", text, re.I)
    if m:
        return int(m.group(1).replace(".", ""))
    m = re.search(r"\b(\d[\d.]*)\s*(?:pcs\s+|buah\s+|biji\s+)?(?:%s)" % kb.all_alias_pattern(), text, re.I)
    if m:
        return int(m.group(1).replace(".", ""))
    return None


def parse_custom_spec(text: str) -> Optional[Dict[str, float]]:
    low = text.lower()
    if re.search(r"\b(standar|standard|default|biasa|ikut template|ikut file)\b", low):
        return dict(kb.ID_CARD_DEFAULT)
    val = field(text, "ukuran") or text
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:cm)?\s*[x×*]\s*(\d+(?:[.,]\d+)?)\s*(?:cm)?", val, re.I)
    if m:
        w = float(m.group(1).replace(",", "."))
        h = float(m.group(2).replace(",", "."))
        if w > 0 and h > 0:
            return {"width_cm": w, "height_cm": h}
    return None


def parse_name(text: str) -> Optional[str]:
    v = field(text, "nama")
    if v:
        return v
    m = re.search(r"\b(?:atas nama|a\.n\.?)\s+([^\n,;]+)", text, re.I)
    return m.group(1).strip() if m else None


def is_name_reply(text: str) -> bool:
    name = text.strip()
    if not 1 < len(name) <= 60 or len(name.split()) > 8:
        return False
    if re.match(r"^(?:belum|nanti|tunggu|sebentar|saya|kami|tolong|mungkin|kayaknya|bentar)\b", name, re.I):
        return False
    return bool(re.fullmatch(r"[^\W\d_][\w .’'&()\-]*", name))


def parse_message(text: str, current_product: Optional[str] = None, asking: Optional[str] = None,
                  today: Optional[date] = None) -> Tuple[dict, List[str]]:
    if asking == "customer_name" and is_name_reply(text) and re.match(
        r"^(?:panitia|tim|himpunan|bem|hma|hima|pt|cv)\b", text.strip(), re.I
    ):
        return {"customer_name": text.strip()}, []
    found: dict = {}
    warnings: List[str] = []
    free_text = ALL_FIELDS.sub(" ", text)

    # produk
    prod_text = field(text, "produk") or free_text
    product, others = kb.find_product(prod_text)
    if product is None and prod_text != free_text:
        product, others = kb.find_product(free_text)
    if product:
        found["product_code"] = product["code"]
        if others:
            warnings.append("Satu pesanan untuk satu produk dulu. Saya catat %s, dan %s bisa dipesan terpisah." % (product["name"], ", ".join(others)))
    active = product or kb.get_product(current_product)

    # bahan
    if active and active["materials"]:
        mat = kb.find_material(field(text, "bahan") or free_text, active)
        if mat:
            found["material_code"] = mat["code"]
        elif asking == "material_code" and tidak_tahu(text):
            found["material_code"] = "TBD"

    # jumlah, ukuran, ukuran custom
    qty_field = field(text, "jumlah")
    q = parse_quantity(f"Jumlah: {qty_field}" if qty_field else free_text)
    if q is None and asking == "quantity" and re.fullmatch(r"\s*\d[\d.]*\s*(pcs|pc|buah)?\s*", text.lower()):
        q = int(re.search(r"\d[\d.]*", text).group(0).replace(".", ""))
    if q is not None and q > 0:
        found["quantity"] = q
    if active is None or active["size_mode"] == "chart":
        size_field = field(text, "ukuran")
        size_text = f"Ukuran: {size_field}" if size_field else free_text
        sizes = parse_sizes(size_text)
        if sizes:
            found["sizes"] = sizes
        else:
            one = parse_single_size(size_text, asking)
            if one:
                found["single_size"] = one
    if active and active["size_mode"] == "custom":
        spec = parse_custom_spec(field(text, "ukuran") or free_text)
        if spec:
            found["custom_spec"] = spec
            if not (3 <= spec["width_cm"] <= 30 and 3 <= spec["height_cm"] <= 30):
                warnings.append("Ukuran tidak biasa, admin akan memeriksa kembali.")

    # tenggat
    dl, warn = parse_date(field(text, "tenggat", "deadline") or free_text, today)
    if dl:
        found["deadline"] = dl
    if warn:
        warnings.append(warn)

    # catatan dan nama
    note = field(text, "catatan")
    if note:
        found["notes"] = note
    name = parse_name(text)
    if name:
        found["customer_name"] = name
    elif asking == "customer_name" and not found and is_name_reply(text):
        found["customer_name"] = text.strip()
    return found, warnings
