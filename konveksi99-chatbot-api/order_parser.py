"""Mengambil data pesanan dari teks bebas pelanggan memakai aturan (regex).

Fungsi utama: parse_message(teks, ...) -> (data_yang_ditemukan, daftar_peringatan)
"""
import re
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

import knowledge as kb
from dialogue import DATE_KEYS, KEYS, TIME_KEYS, WHATSAPP_KEYS
from nlp import preprocess

MONTHS = {
    "januari": 1, "jan": 1, "februari": 2, "feb": 2, "maret": 3, "mar": 3, "april": 4, "apr": 4,
    "mei": 5, "juni": 6, "jun": 6, "juli": 7, "jul": 7, "agustus": 8, "agu": 8, "agt": 8,
    "september": 9, "sept": 9, "sep": 9, "oktober": 10, "okt": 10, "november": 11, "nov": 11,
    "desember": 12, "des": 12,
}
PICKUP_TIME = re.compile(
    r"\b(?:pukul|jam)\s+(\d{1,2})(?:[:.](\d{2}))?(?![\d:.])\b(?:\s+(pagi|siang|sore|malam))?", re.I
)
SIZE_TOKEN = "xxxxl|xxxl|xxl|xl|4xl|3xl|2xl|xs|s|m|l"
COUNT_WORDS = {
    "satu": 1, "sebuah": 1, "sepotong": 1, "dua": 2, "tiga": 3, "empat": 4,
    "lima": 5, "enam": 6, "tujuh": 7, "delapan": 8, "sembilan": 9, "sepuluh": 10,
}
UNITS_WORDS = "|".join(word for word, number in COUNT_WORDS.items() if number < 10 and word not in {"sebuah", "sepotong"})
COUNT_TOKEN = (
    rf"\d+(?:\.\d{{3}})*|sebelas|(?:{UNITS_WORDS})\s+belas"
    rf"|(?:{UNITS_WORDS})\s+puluh(?:\s+(?:{UNITS_WORDS}))?|" + "|".join(COUNT_WORDS)
)
UNIT_TOKEN = r"pcs|pc|buah|biji|potong|lembar|helai|stel|set|pasang|unit"
COUNT_END = rf"(?=\b|(?:{UNIT_TOKEN})\b)(?!\s+(?:belas|puluh|ratus|ribu|juta|lusin)\b)"
SIZE_FIRST = re.compile(
    rf"\b(?P<size>{SIZE_TOKEN})(?:\s*-?\s*nya)?\s*[:=x\-]?\s*"
    rf"(?:(?:sebanyak|jadi)\s+)?(?P<count>{COUNT_TOKEN}){COUNT_END}"
    rf"(?:\s*(?:{UNIT_TOKEN})\b)?",
    re.I,
)
COUNT_FIRST = re.compile(
    rf"\b(?P<count>{COUNT_TOKEN}){COUNT_END}(?:\s*(?:{UNIT_TOKEN})\b)?\s+"
    rf"(?:(?:ukuran|ukura|ukrn|size)\s+)?(?P<size>{SIZE_TOKEN})\b",
    re.I,
)
MONTH_ALT = "|".join(sorted(MONTHS, key=len, reverse=True))
FIELD_END = rf"(?=\s+\b(?:{KEYS})\s*[:=]|[\n;]|$)"
ALL_FIELDS = re.compile(rf"\b(?:{KEYS})\s*[:=]\s*(.+?){FIELD_END}", re.I)
WHATSAPP_PATTERN = r"^\+628[0-9]{8,11}$"
WEEKDAYS = ("senin", "selasa", "rabu", "kamis", "jumat", "sabtu", "minggu")
UNFORMATTED_NAME = re.compile(
    r"\b(?:nama(?:nya)?\s+(?:saya|aku|kami|pemesan)(?:\s+adalah)?(?:\s*[:=]\s*|\s+)|atas nama\s+|a\.n\.?(?:\s+|:\s*))"
    r"([^\n,;]+?)(?=\s+(?:(?:dan|dengan|lalu|kemudian)\s+)?(?:jumlah|ukuran|pickup|tenggat|deadline|mau|ingin)\b|[\n,;]|$)",
    re.I,
)


def field(text: str, *names: str) -> Optional[str]:
    """Ambil isi dari baris berformat 'Nama: Budi' (berhenti di baris baru atau kunci berikutnya)."""
    pat = rf"\b(?:{'|'.join(names)})\s*[:=]\s*(.+?){FIELD_END}"
    m = re.search(pat, text, re.I)
    return m.group(1).strip() if m else None


def parse_whatsapp(value: str) -> Optional[str]:
    number = re.sub(r"[\s-]+", "", value.strip())
    if number.startswith("08"):
        number = "+62" + number[1:]
    elif number.startswith("628"):
        number = "+" + number
    return number if re.fullmatch(WHATSAPP_PATTERN, number) else None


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
        m = re.search(r"\b(\d{1,2})\s*(%s)\b\.?(?:\s+(\d{4}|\d{2})\b)?" % MONTH_ALT, low)
        if m:
            year = int(m[3]) + (2000 if len(m[3]) == 2 else 0) if m[3] else today.year
            d = _mk(year, MONTHS[m[2]], int(m[1]))
            if not d:
                return None, "Tanggal itu tidak ada di kalender. Kirim tanggal lengkap yang akan datang."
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
    weekday = specified_weekday(text)
    if weekday and WEEKDAYS[d.weekday()] != weekday:
        return None, f"Tanggal {d.strftime('%d-%m-%Y')} jatuh pada hari {WEEKDAYS[d.weekday()]}. Hari atau tanggal mana yang dimaksud?"
    return d.strftime("%Y%m%d"), None


def specified_weekday(text: str) -> Optional[str]:
    norm = preprocess(text.replace("'", ""))
    match = re.search(rf"\b(?:hari\s+)?({'|'.join(WEEKDAYS)})\s+(?:tanggal\b|\d)", norm)
    return match[1] if match else None


def propose_partial_date(text: str, today: date) -> Tuple[Optional[str], Optional[str]]:
    """Baca tanggal relatif atau tanpa bulan untuk dikonfirmasi pelanggan."""
    norm = preprocess(text.replace("'", ""))
    relative = re.search(r"\b(hari ini|besok|lusa)\b", norm)
    if relative:
        offset = {"hari ini": 0, "besok": 1, "lusa": 2}[relative[1]]
        return (today + timedelta(days=offset)).strftime("%Y%m%d"), None
    m = re.search(r"\btanggal\s+(\d{1,2})(?:\s+(?:ya|kak|admin|ini|saja))*$", norm)
    if not m:
        return None, None
    day = int(m[1])
    if not 1 <= day <= 31:
        return None, "Tanggal itu tidak valid. Tulis tanggal, bulan, dan tahun."
    weekday = specified_weekday(text)
    for offset in range(3):
        year, month = divmod(today.month - 1 + offset, 12)
        candidate = _mk(today.year + year, month + 1, day)
        if not candidate or candidate < today:
            continue
        if weekday and WEEKDAYS[candidate.weekday()] != weekday:
            return None, f"Tanggal {day} terdekat jatuh pada hari {WEEKDAYS[candidate.weekday()]}. Sebutkan juga bulan dan tahunnya supaya saya bisa cek tanggal yang kamu maksud."
        return candidate.strftime("%Y%m%d"), None
    return None, "Sebutkan tanggal, bulan, dan tahun supaya saya bisa cek tanggal yang kamu maksud."


def count_value(count: str) -> int:
    if count[0].isdigit():
        return int(count.replace(".", ""))
    word, *tail = count.lower().split()
    if word == "sebelas":
        return 11
    value = COUNT_WORDS[word]
    if not tail:
        return value
    if tail[0] == "belas":
        return 10 + value
    return 10 * value + (COUNT_WORDS[tail[1]] if len(tail) > 1 else 0)


def extract_size_counts(text: str) -> Tuple[Dict[str, int], str]:
    """Kembalikan pembagian ukuran dan teks yang masih bisa memuat total terpisah."""
    forward = list(SIZE_FIRST.finditer(text))
    reverse = list(COUNT_FIRST.finditer(text))
    # Pada pola "5 S 3 XL 2 M", angka di depan ukuran pertama menandai formatnya.
    if len(reverse) >= 2 and re.match(rf"^\s*(?:ukuran\s+)?(?:{COUNT_TOKEN})\s+(?:{SIZE_TOKEN})\b", text, re.I):
        matches = reverse
    else:
        matches = forward + [
            m for m in reverse if not any(m.start() < other.end() and other.start() < m.end() for other in forward)
        ]
        matches.sort(key=lambda m: m.start())
    sizes: Dict[str, int] = {}
    remaining, end = [], 0
    for match in matches:
        size = kb.normalize_size(match["size"])
        sizes[size] = sizes.get(size, 0) + count_value(match["count"])
        remaining.append(text[end:match.start()])
        end = match.end()
    remaining.append(text[end:])
    return sizes, " ".join(remaining)


def parse_sizes(text: str) -> Dict[str, int]:
    return extract_size_counts(field(text, "ukuran") or text)[0]


def tidak_tahu(text: str) -> bool:
    """Jawaban singkat seperti 'belum tahu' atau 'terserah admin' (bukan pertanyaan)."""
    low = preprocess(text)
    if "?" in text or len(low.split()) > 6:
        return False
    return re.search(r"\b(belum tahu|belum tau|belum yakin|bingung|terserah|bebas|diskusi|ikut admin|dibantu admin|serah admin)\b", low) is not None


def parse_single_size(text: str, asking: Optional[str] = None) -> Optional[str]:
    """Ukuran tanpa jumlah, misalnya '1 kaos s' atau 'ukuran xl'."""
    low = text.lower().strip()
    if "?" in low or "berapa" in low:
        return None
    m = re.search(r"\b(?:ukuran|ukura|ukrn|size|semua(?:nya)?|seluruhnya)\b\s*[:=]?\s*(%s)\b" % SIZE_TOKEN, low)
    if not m:
        m = re.search(r"(?:%s)\s+(?:(?:ukuran|size)\s+)?(%s)\b" % (kb.all_alias_pattern(), SIZE_TOKEN), low)
    if not m and asking == "sizes":
        m = re.fullmatch(r"\s*(%s)\s*" % SIZE_TOKEN, low)
    return kb.normalize_size(m.group(1)) if m else None


def parse_quantity(text: str) -> Optional[int]:
    total = re.search(
        rf"\b(?:jumlah(?:nya)?|total(?:nya)?)\s*[:=]?\s*(?:(?:jadi|menjadi|ke)\s+)?({COUNT_TOKEN}){COUNT_END}",
        text, re.I,
    )
    if total:
        return count_value(total[1])
    amount = re.search(rf"\b({COUNT_TOKEN})\s*(?:{UNIT_TOKEN})\b", text, re.I)
    if amount:
        return count_value(amount[1])
    product_amount = re.search(rf"\b({COUNT_TOKEN})\s+(?:{kb.all_alias_pattern()})", text, re.I)
    if product_amount:
        return count_value(product_amount[1])
    product_amount = re.search(
        rf"(?:{kb.all_alias_pattern()})\s+({COUNT_TOKEN}){COUNT_END}(?:\s+(?:kak|ya))*\s*$", text, re.I,
    )
    if product_amount:
        return count_value(product_amount[1])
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
    m = UNFORMATTED_NAME.search(text)
    if not m:
        return None
    name = re.sub(r"\s+(?:kak|admin|ya)$", "", m[1].strip(), flags=re.I)
    return name if is_name_reply(name) else None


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
    whatsapp = field(text, WHATSAPP_KEYS)
    if whatsapp is None and asking == "customer_whatsapp" and re.fullmatch(r"[+0-9][0-9+\s-]*", text.strip()):
        whatsapp = text
        text = ""
    if whatsapp is not None:
        number = parse_whatsapp(whatsapp)
        if number:
            found["customer_whatsapp"] = number
        else:
            warnings.append("Nomor WhatsApp belum dicatat. Masukkan nomor HP Indonesia yang diawali 08 atau +628.")
    free_text = UNFORMATTED_NAME.sub(" ", ALL_FIELDS.sub(" ", text))

    # produk
    product_field = field(text, "produk")
    prod_text = product_field or free_text
    product, others = kb.find_product(prod_text)
    if product is None and prod_text != free_text:
        product, others = kb.find_product(free_text)
    if product:
        found["product_code"] = product["code"]
        if others:
            warnings.append(
                f"Saya catat {product['name']} di baris ini. Untuk {', '.join(others)}, "
                "gunakan ‘tambah produk’ diikuti nama dan rincian produknya agar jumlah dan ukuran tercatat di baris yang tepat."
            )
    active = product or kb.get_product(current_product)

    # bahan
    if active and active["materials"]:
        explicit_material = field(text, "bahan")
        material_text = explicit_material or free_text
        candidates = kb.material_options(material_text, active)
        mat = kb.find_material(material_text, active) if len(candidates) == 1 else None
        if mat:
            found["material_code"] = mat["code"]
        elif asking == "material_code" and tidak_tahu(text):
            found["material_code"] = "TBD"
        else:
            requested = re.search(r"\b(?:mau|ingin|pilih|pakai|pake)\s+bahan\s+([^\n,;]+?)(?=\s+(?:dengan|jumlah|ukuran|kak|ya)\b|[\n,;]|$)", free_text, re.I)
            requested_name = explicit_material or (requested[1].strip() if requested else None)
            if candidates:
                warnings.append("Untuk %s, sebutkan bahan lengkapnya: %s." % (active["name"], ", ".join(m["name"] for m in candidates)))
            elif requested_name or product:
                others = kb.materials_for_other_products(requested_name or free_text, active["code"])
                if others:
                    warnings.append(f"Pilihan kain itu tercantum untuk {others}. Bahan draf {active['name']} belum dipilih.")
                elif requested_name:
                    warnings.append(f"Saya belum menemukan bahan '{requested_name}' di pilihan {active['name']}. Bisa cek kembali namanya?")

    # jumlah, ukuran, ukuran custom
    qty_field = field(text, "jumlah")
    quantity_text = free_text
    if active is None or active["size_mode"] == "chart":
        size_field = field(text, "ukuran")
        sizes, rest = extract_size_counts(size_field or free_text)
        if not size_field:
            quantity_text = rest
        if sizes:
            found["sizes"] = sizes
        else:
            one = parse_single_size(f"Ukuran: {size_field}" if size_field else free_text, asking)
            if one:
                found["single_size"] = one
    q = parse_quantity(f"Jumlah: {qty_field}" if qty_field else quantity_text)
    if q is None and product_field:
        q = parse_quantity(product_field)
    if q is None and asking == "quantity":
        bare_count = re.fullmatch(rf"\s*({COUNT_TOKEN})\s*(?:{UNIT_TOKEN})?\s*", text, re.I)
        if bare_count:
            q = count_value(bare_count[1])
    if q is not None and q > 0:
        has_separate_total = qty_field or re.search(r"\b(?:jumlah\w*|total\w*)\b", quantity_text, re.I)
        if found.get("single_size") and not has_separate_total:
            found["sizes"] = {found.pop("single_size"): q}
        else:
            found["quantity"] = q
    if active and active["size_mode"] == "custom":
        spec = parse_custom_spec(field(text, "ukuran") or free_text)
        if spec:
            found["custom_spec"] = spec
            if not (3 <= spec["width_cm"] <= 30 and 3 <= spec["height_cm"] <= 30):
                warnings.append("Ukuran tidak biasa, admin akan memeriksa kembali.")

    # tenggat
    date_field = field(text, DATE_KEYS)
    dl, warn = parse_date(date_field or free_text, today)
    if not (dl or warn) and (asking == "deadline" or date_field or re.search(r"\b(?:tenggat|deadline|pickup|pick up|ambil|diambil|kirim|dikirim|dibutuhkan)\b", free_text, re.I)):
        # Hari relatif disebut sebagai detail pesanan, misalnya "dikirim lusa".
        if re.search(r"\b(?:hari ini|besok|lusa)\b", preprocess(date_field or free_text)):
            dl, warn = propose_partial_date(date_field or free_text, today or date.today())
    if dl:
        found["deadline"] = dl
    if warn:
        warnings.append(warn)
    elif date_field and not dl:
        warnings.append("Tulis tanggal pengambilan lengkap, misalnya 20 Desember 2099.")

    time_field = field(text, TIME_KEYS)
    time_source = date_field or free_text
    time_input = "jam " + re.sub(r"\s+wib$", "", time_field, flags=re.I) if time_field else time_source
    pickup_time = PICKUP_TIME.fullmatch(time_input) if time_field else PICKUP_TIME.search(time_input)
    if time_field and preprocess(time_field) in {"belum tahu", "belum pasti", "hapus"}:
        found["pickup_time"] = None
    elif time_field or dl or (asking == "deadline" and pickup_time):
        if pickup_time:
            hour, minute = int(pickup_time[1]), int(pickup_time[2] or 0)
            period = (pickup_time[3] or "").lower()
            if 0 < hour < 12 and period in {"siang", "sore", "malam"}:
                hour += 12
            if hour < 24 and minute < 60 and not re.search(r"\bwit(?:a)?\b", time_input, re.I):
                found["pickup_time"] = f"{hour:02}:{minute:02}"
        if "pickup_time" not in found and (time_field or re.search(r"\b(?:jam|pukul)\s+\d", time_source)):
            warnings.append("Jam pengambilan belum dicatat. Pakai format 24 jam WIB, misalnya ‘jam pickup: 15:30’.")

    # catatan dan nama
    note = field(text, "catatan")
    if note:
        found["notes"] = note
    color = field(text, "warna")
    if color:
        found["color_name"] = color
    name = parse_name(text)
    if name:
        found["customer_name"] = name
    elif asking == "customer_name" and not found and is_name_reply(text):
        found["customer_name"] = text.strip()
    return found, warnings
