"""Pembersihan teks chat sebelum masuk ke model."""
import re

# Singkatan umum di chat -> kata baku
SLANG = {
    "gk": "tidak", "ga": "tidak", "gak": "tidak", "nggak": "tidak", "engga": "tidak", "tdk": "tidak",
    "brp": "berapa", "bs": "bisa", "yg": "yang", "psn": "pesan", "pesen": "pesan", "hrg": "harga",
    "dgn": "dengan", "utk": "untuk", "krn": "karena", "sdh": "sudah", "udh": "sudah", "blm": "belum",
    "gmn": "bagaimana", "gimana": "bagaimana", "bgmn": "bagaimana", "kk": "kak", "min": "admin",
    "aj": "saja", "aja": "saja", "sy": "saya", "gw": "saya", "gue": "saya", "aku": "saya",
    "ukrn": "ukuran", "sz": "size", "bhn": "bahan", "kain": "bahan", "pesenan": "pesanan",
    "belim": "belum", "tau": "tahu", "disini": "di sini", "tgl": "tanggal",
    "tabya": "tanya", "ukura": "ukuran", "carae": "cara",
}


def preprocess(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)  # buang tanda baca
    return " ".join(SLANG.get(t, t) for t in text.split())
