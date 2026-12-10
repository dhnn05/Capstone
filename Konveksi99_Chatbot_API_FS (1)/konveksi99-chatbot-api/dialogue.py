"""Kenali bagian konsultasi dan bagian pengisian draf dari satu pesan."""

import re

from nlp import preprocess

DATE_KEYS = r"tanggal pickup|tanggal ambil|pickup|tenggat|deadline"
TIME_KEYS = r"jam pickup|jam ambil|jam pengambilan"
WHATSAPP_KEYS = r"(?:nomor\s+|no\.?\s*)?(?:whatsapp|wa)"
KEYS = rf"nama|produk|bahan|jumlah|ukuran|warna|catatan|{WHATSAPP_KEYS}|{TIME_KEYS}|{DATE_KEYS}"


_ORDER_START = re.compile(
    r"^(?:(?:halo|hai|ok|oke|baik|sip|kak|admin|saya)\s+)*(?:mau\s+|ingin\s+|pengen\s+)?"
    r"(?:pesan|order|bikin|buat)(?:\s|$)"
)
_UPDATE = re.compile(
    r"^(?:(?:kak|admin|tolong|saya|mau|ingin)\s+)*"
    r"(?:catat|ubah|ganti|koreksi|revisi|edit|pilih|pakai|pake|pakaiin|ambil|tambah(?:kan|an)?)\b"
)
CONSULT_FIRST = re.compile(
    r"^(?:(?:halo|hai|kak|admin|saya|oke|ok)\s+)*(?:(?:mau|ingin|boleh)\s+)?"
    r"(?:tanya(?: tanya)?|bertanya)(?:\s+(?:dulu|kak|admin|ya|saja))*$"
)
_ADD_INSTRUCTION = re.compile(
    r"^(?:(?:dan|kak|admin|tolong|saya|mau|ingin|sekalian)\s+)*(?:tambah(?:kan|an)?|ada tambahan)\b"
)
_ADD_INQUIRY = re.compile(
    r"^(?:(?:dan|kak|admin)\s+)*(?:kalau|kalo|jika|boleh|bisa|apa bisa|apakah bisa)"
    r"\s+(?:(?:saya|mau|boleh|bisa)\s+)*tambah(?:kan|an)?\b"
)
_ADD_DENIAL = re.compile(r"\b(?:tidak|jangan|belum)\s+(?:(?:jadi|mau|ingin)\s+)?tambah(?:kan|an)?\b")
_QUESTION = re.compile(
    r"\b(?:apa|apakah|berapa|kapan|bagaimana|mana|kenapa|mengapa|adakah|bisakah|bedanya|atau|vs|versus)\b"
    r"|\b(?:bisa|boleh)\s+(?:langsung\s+)?(?:pesan|order|buat|bikin|kirim|dikirim|bayar|custom|selesai|jadi|diambil|lihat)\b"
    r"|\b(?:cocok|bagus|enak|nyaman)\s+(?:untuk|buat|dipakai|tidak)\b"
    r"|\b(?:tanya|minta)(?:\s+(?:info|cek|informasi))?\s+(?:dp|harga|bahan|ukuran|katalog|ongkir)\b"
    r"|^(?:(?:kak|admin)\s+)*(?:ada|tersedia)\s+(?:bahan|ukuran|size|opsi)\b"
    r"|\btidak(?:\s+(?:ya|kak|admin))*$"
)
_CONDITIONAL = re.compile(r"^(?:(?:kak|admin)\s+)*(?:kalau|kalo|jika|misal(?:nya)?|andaikan|selain)\b")
_NEGATIVE_ORDER = re.compile(
    r"\b(?:belum|tidak|jangan)\s+(?:(?:jadi|mau|ingin)\s+)?(?:pesan|order|catat|ganti|ubah|pakai|tambah(?:kan|an)?)\b"
)
_SOCIAL = re.compile(
    r"^(?:(?:halo|hai|selamat (?:pagi|siang|sore|malam)|terima kasih|makasih|terimakasih|"
    r"thanks|sip|oke|ok|iya|baik|siap|tidak dulu)(?:\s+(?:ya|kak|admin|banget|banyak))*)$"
)
WELL_BEING = re.compile(r"^(?:(?:halo|hai|kak)\s+)*(?:bagaimana|apa|gimana)\s+kabar(?:nya)?(?:\s+(?:kak|admin))?$")
MATERIAL_CHOICE = re.compile(r"^(?:(?:kemudian|lalu|terus)\s+)?(?:(?:saya|kak)\s+)*(?:mau|ingin|pilih|pakai|pake)\s+bahan\b")

# Koma pada ukuran (S 10, M 20) dan ukuran khusus (8,6 x 5,4) tetap utuh.
_CLAUSE_START = (
    r"(?:dp|harga(?:nya)?|biaya(?:nya)?|ongkir|bahan(?:nya)?|ukuran(?:nya)?|size|"
    r"minimal|minimum|berapa|gimana|bagaimana|kapan|apa(?:kah)?|ada|selain|"
    r"(?:(?:tolong|mau|ingin)\s+)?(?:catat|ubah|ganti|koreksi|pilih|pakai|pesan|order|tambah(?:kan)?)|"
    r"(?:(?:kemudian|lalu|terus)\s+)?(?:mau|ingin)\s+bahan)\b"
)
_MIXED_BOUNDARY = re.compile(
    rf",\s*(?={_CLAUSE_START})|\s+(?:kemudian|lalu|terus|btw|sekalian|dan|ya)\s+(?={_CLAUSE_START})",
    re.IGNORECASE,
)

# Topik yang punya penanda jelas bisa dikenali meski tidak ada tanda tanya.
_FAQ_HINTS = [
    ("tanya_terlaris", r"\b(?:terlaris|bestseller|best seller|paling (?:laris|laku|banyak dipesan|sering dibeli|sering dipesan))\b"),
    ("tanya_minimum", r"\b(?:moq|minimal (?:order|pesan|pemesanan|jumlah|berapa|bikin|pcs)|minimum|paling sedikit|(?:pesan|bikin|order|buat) satuan)\b"),
    ("tanya_pengerjaan", r"\b(?:lead time|pengerjaan\w*|berapa lama|lama (?:produksi|jadinya)|(?:kapan|bisa) (?:jadi|selesai|ready)|estimasi (?:jadi|produksi))\b"),
    ("tanya_desain", r"\b(?:desain|design|logo|mockup|format file|acc)\b"),
    ("tanya_pengiriman", r"\b(?:ongkir|pengiriman|dikirim|kirim|ekspedisi|kurir|diambil|ambil sendiri|pickup|pick up|antar)\b"),
    ("tanya_dp", r"\b(?:dp|uang muka|bayar muka|down payment|pelunasan|lunas|pembayaran|bayar)\b"),
    ("tanya_harga", r"\b(?:harga\w*|biaya\w*|tarif|rupiah|penawaran|mahal\w*|murah\w*|termahal|termurah)\b"),
    ("tanya_rekomendasi", r"\b(?:(?:di)?rekomendasi\w*|saran|disarankan|cocok|nyaman\w*|bagusan|terbaik|bagusnya|bedanya|perbedaan|bandingkan|vs|versus)\b"),
    ("tanya_ukuran", r"\b(?:ukuran\w*|size\w*|tabel ukuran|lebar\w*|panjang\w*|dimensi|cm)\b"),
    ("tanya_bahan", r"\b(?:bahan\w*|material\w*|kain\w*)\b"),
    ("tanya_cara_order", r"\b(?:cara|alur|proses|langkah|cara pesan)\b"),
    ("tanya_produk", r"\b(?:produk\w*|katalog|selain|jual\w*|pilihan produk|apa saja)\b"),
    ("tanya_harga", r"\b(?:bujet|budget|anggaran)\b"),
]
_FAQ_HINTS = [(label, re.compile(pattern)) for label, pattern in _FAQ_HINTS]
_ADMIN_CONTACT = re.compile(r"\b(?:hubungi|kontak|chat|whatsapp|wa|nomor|link)\b.{0,20}\badmin\b|\blangsung\s+ke\s+admin\b")
_DESIGN_CONTACT = re.compile(r"\b(?:desain\w*|design|logo|mockup|format file|file desain)\b")
_PAYMENT_CONTACT = re.compile(r"\b(?:bayar\w*|pembayaran\w*|dp|uang muka|pelunasan|transfer|rekening|qris)\b")


def order_instruction(text: str) -> bool:
    """Pesan permulaan pesanan yang eksplisit."""
    norm = preprocess(text)
    return bool(_ORDER_START.search(norm) and not _NEGATIVE_ORDER.search(norm))


def update_instruction(text: str) -> bool:
    return bool(_UPDATE.search(preprocess(text)))


def noncommittal(text: str) -> bool:
    norm = preprocess(text)
    return bool(_CONDITIONAL.search(norm) or _NEGATIVE_ORDER.search(norm))


def size_add_instruction(text: str) -> bool:
    norm = preprocess(text)
    return bool(_ADD_INSTRUCTION.match(norm) and not re.search(r"\b(?:tidak|jangan|belum|bisa|boleh)\b", norm)
                and not question_topic(text)[0])


def size_add_inquiry(text: str) -> bool:
    norm = preprocess(text)
    return bool(_ADD_INQUIRY.match(norm) and not _ADD_DENIAL.search(norm))


def size_add_denial(text: str) -> bool:
    return bool(_ADD_DENIAL.search(preprocess(text)))


def draft_total_question(text: str) -> bool:
    norm = preprocess(text)
    if re.search(r"\b(?:harga\w*|biaya\w*|rupiah|dp|bayar|ongkir)\b", norm):
        return False
    return bool(
        re.search(r"\b(?:kenapa|mengapa|kok|bukannya|harusnya)\b", norm)
        and re.search(r"\b(?:jumlah\w*|total\w*)\b", norm)
        or re.search(r"\b(?:berapa\s+(?:jumlah|total)\w*|(?:jumlah|total)\w*\s+(?:pesanan\w*\s+)?berapa)\b", norm)
    )


def social_message(text: str) -> bool:
    norm = preprocess(text)
    return bool(_SOCIAL.fullmatch(norm) or WELL_BEING.fullmatch(norm))


def question_topic(text: str) -> tuple[bool, str | None]:
    norm = preprocess(text)
    # Nama, catatan, dan kolom eksplisit bisa memuat kata yang lazim muncul di FAQ.
    if re.match(rf"^(?:atas nama|{KEYS})\s*[:=]", text.strip(), re.I):
        return False, None
    # Pilihan bahan eksplisit bisa mengandung salah ketik, misalnya "mau bahan kapan".
    # Tetap tangkap detail lain dan minta pelanggan mengonfirmasi bahan yang dimaksud.
    if "?" not in text and MATERIAL_CHOICE.search(norm) and not re.search(r"\b(?:apa|apakah|berapa|mana|bagaimana|atau)\b", norm):
        return False, None
    direct_question = "?" in text or bool(_QUESTION.search(norm))
    if not direct_question and (order_instruction(text) or update_instruction(text)):
        return False, None
    if _DESIGN_CONTACT.search(norm) and (direct_question or not noncommittal(text)):
        return True, "tanya_desain"
    if _PAYMENT_CONTACT.search(norm) and (direct_question or not noncommittal(text)):
        return True, "tanya_dp"
    if _ADMIN_CONTACT.search(norm):
        return True, "tanya_admin"

    # Harga per satuan berbeda dari pertanyaan apakah toko menerima satu pcs.
    if re.match(r"^(?:harga\w*|biaya\w*|tarif)\b", norm):
        return True, "tanya_harga"
    if re.match(r"^(?:dp|uang muka)\b", norm):
        return True, "tanya_dp"
    if re.search(r"\b(?:cara|alur|langkah|prosedur)\s+(?:pesan|order|pemesanan|bikin)\b", norm):
        return True, "tanya_cara_order"
    if re.search(r"\b(?:jual\w*|katalog|daftar produk|produk apa)\b", norm):
        return True, "tanya_produk"

    short_topic = (
        re.fullmatch(r"(?:dp\w*|harga\w*|biaya\w*|ongkir|moq|lead time)(?:\s+(?:ya|kak|admin))?", norm)
        or re.match(r"^(?:tabel ukuran|size chart|daftar bahan|info (?:harga|ukuran|bahan))\b", norm)
        or re.search(r"\b(?:(?:tarif|biaya)\s+(?:kurir|pengiriman|kirim)|ongkir ke)\b", norm)
    )
    if not direct_question and not short_topic:
        return False, None
    for label, pattern in _FAQ_HINTS:
        if pattern.search(norm):
            return True, label
    return True, None


def message_clauses(text: str) -> list[str]:
    """Pisahkan permintaan campuran dan pertahankan bagian yang masih satu pertanyaan."""
    clauses = []
    for sentence in re.split(r"[\r\n;]+|(?<=[?!])\s+|(?<!a\.n\.)(?<!\bno\.)(?<=\.)\s+(?=[A-Za-z])", text, flags=re.I):
        sentence = sentence.strip(" ,")
        start = 0
        for boundary in _MIXED_BOUNDARY.finditer(sentence):
            before = sentence[start:boundary.start()]
            after = sentence[boundary.end():]
            before_question, before_topic = question_topic(before)
            after_question, after_topic = question_topic(after)
            questions_differ = before_topic and after_topic and before_topic != after_topic
            if (after_question and not before_question and not noncommittal(before)) or questions_differ or (
                (update_instruction(after) or MATERIAL_CHOICE.match(preprocess(after))) and not after_question
            ):
                clauses.append(before.strip(" ,"))
                start = boundary.end()
        if sentence[start:]:
            clauses.append(sentence[start:])
    return clauses
