"""Mesin percakapan: mengatur alur dari pesan masuk sampai draf pesanan tersimpan."""
import csv
import json
import os
import re
import urllib.request
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional

import knowledge as kb
from nlp import preprocess
from order_parser import parse_message
from train import load_model

BASE = Path(__file__).parent
DRAFTS_PATH = BASE / "data" / "drafts.jsonl"   # tempat draf pesanan disimpan
UNLABELED_PATH = BASE / "data" / "unlabeled.csv"  # pesan yang dijawab dengan keyakinan rendah (untuk ditinjau)
DASHBOARD_URL = os.environ.get("DASHBOARD_URL")  # opsional: alamat endpoint dashboard
THRESHOLD = 0.35                                 # ambang keyakinan model

SESSIONS: Dict[str, dict] = {}
_MODEL = None

CANCEL = {"batal", "cancel", "reset", "ulang"}
YES = {"setuju", "ya", "iya", "ok", "oke", "sesuai", "benar", "lanjut", "siap", "yes", "y", "betul"}
CHANGE = {"ubah", "edit", "ganti", "revisi", "koreksi", "salah", "tidak", "belum sesuai", "tidak sesuai"}

FIELD_LABEL = {"product_code": "produk", "material_code": "bahan", "sizes": "ukuran", "quantity": "jumlah",
               "custom_spec": "ukuran custom", "deadline": "tenggat", "customer_name": "nama pemesan"}


def _model():
    global _MODEL
    if _MODEL is None:
        _MODEL = load_model()
    return _MODEL


def predict_intent(text: str):
    model = _model()
    proba = model.predict_proba([preprocess(text)])[0]
    i = int(proba.argmax())
    return str(model.classes_[i]), float(proba[i])


def maybe_log(text: str, intent: str, conf: float):
    """Simpan pesan berkeyakinan rendah supaya bisa diberi label dan dipakai melatih ulang."""
    if conf >= 0.6:
        return
    new = not UNLABELED_PATH.exists()
    UNLABELED_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(UNLABELED_PATH, "a", newline="", encoding="utf8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["text", "tebakan_bot", "keyakinan", "intent_yang_benar"])
        w.writerow([text, intent, round(conf, 3), ""])


def new_session() -> dict:
    return {"state": None, "asking": None, "draft": {}, "raw": []}


def get_session(sid: str) -> dict:
    return SESSIONS.setdefault(sid, new_session())


# ---------- bantuan draf ----------
def missing_fields(d: dict) -> List[str]:
    p = kb.get_product(d.get("product_code"))
    if not p:
        return ["product_code", "deadline", "customer_name"]
    m = []
    if p["materials"] and not d.get("material_code"):
        m.append("material_code")
    if p["size_mode"] == "chart" and not d.get("sizes"):
        m.append("quantity" if d.get("pending_size") else "sizes")
    if p["size_mode"] in ("none", "custom") and not d.get("quantity"):
        m.append("quantity")
    if p["size_mode"] == "custom" and not d.get("custom_spec"):
        m.append("custom_spec")
    if not d.get("deadline"):
        m.append("deadline")
    if not d.get("customer_name"):
        m.append("customer_name")
    return m


def size_mismatch(d: dict) -> Optional[str]:
    if d.get("sizes") and d.get("quantity"):
        total = sum(d["sizes"].values())
        if total != d["quantity"]:
            return "Total ukuran (%d) tidak sama dengan jumlah (%d)." % (total, d["quantity"])
    return None


def public_draft(d: dict) -> Optional[dict]:
    if not d:
        return None
    p = kb.get_product(d.get("product_code"))
    mode = p["size_mode"] if p else None
    item = {
        "product_code": d.get("product_code"),
        "material_code": d.get("material_code"),
        "color_name": None,
        "quantity": d.get("quantity"),
        "size_mode": mode,
        "size_chart_id": p["size_chart"] if p else None,
        "sizes": d.get("sizes") if mode == "chart" else None,
        "custom_spec": d.get("custom_spec") if mode == "custom" else None,
        "notes": d.get("notes"),
        "unit_price_estimate": None,
    }
    return {"customer_name": d.get("customer_name"), "deadline": d.get("deadline"),
            "items": [item], "total_estimate": None}


def format_date(yyyymmdd: str) -> str:
    bulan = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
             "September", "Oktober", "November", "Desember"]
    return "%d %s %s" % (int(yyyymmdd[6:]), bulan[int(yyyymmdd[4:6]) - 1], yyyymmdd[:4])


def summary(d: dict) -> str:
    p = kb.get_product(d["product_code"])
    prod = p["name"]
    mat = kb.material_name(p, d.get("material_code"))
    if mat:
        prod += " (%s)" % mat
    lines = ["Ringkasan pesanan:", "- Atas nama: %s" % d["customer_name"], "- Produk: %s" % prod]
    if p["size_mode"] == "chart":
        lines.append("- Jumlah: %d pcs (%s)" % (d["quantity"], kb.sizes_text(d["sizes"])))
    else:
        lines.append("- Jumlah: %d pcs" % d["quantity"])
    if d.get("custom_spec"):
        cs = d["custom_spec"]
        lines.append("- Ukuran custom: %s x %s cm" % (("%g" % cs["width_cm"]).replace(".", ","), ("%g" % cs["height_cm"]).replace(".", ",")))
    lines.append("- Tenggat: %s" % format_date(d["deadline"]))
    if d.get("notes"):
        lines.append("- Catatan: %s" % d["notes"])
    lines.append("Harga ditetapkan admin setelah konsultasi.")
    lines.append("Sudah sesuai? Balas SETUJU untuk melanjutkan, atau UBAH untuk mengoreksi.")
    return "\n".join(lines)


def prompt_for(field: str, d: dict) -> str:
    p = kb.get_product(d.get("product_code"))
    if field == "product_code":
        return "Produk apa yang ingin dipesan? Pilihan: " + ", ".join(x["name"] for x in kb.PRODUCTS) + "."
    if field == "material_code":
        return "Bahan %s apa yang diinginkan? Pilihan: %s. Ketik \"belum tahu\" kalau ingin dibantu admin." % (
            p["name"], ", ".join(m["name"] for m in p["materials"]))
    if field == "sizes":
        head = "Total %d pcs. Bagaimana pembagian ukurannya?" % d["quantity"] if d.get("quantity") else "Berapa jumlah per ukuran?"
        return "%s Ukuran %s yang tersedia: %s. Contoh: S 10, M 20, L 15." % (head, p["name"], ", ".join(p["allowed_sizes"]))
    if field == "quantity":
        if d.get("pending_size"):
            return "Berapa pcs untuk ukuran %s?" % d["pending_size"]
        return "Berapa jumlah %s yang dipesan (pcs)?" % p["name"]
    if field == "custom_spec":
        return "Ukuran %s berapa (lebar x tinggi, dalam cm)? Contoh: 8,6 x 5,4. Ketik \"standar\" untuk ukuran standar 8,6 x 5,4 cm." % p["name"]
    if field == "deadline":
        return "Kapan pesanan dibutuhkan (tenggat)? Contoh: 20 Desember 2026."
    return "Atas nama siapa pesanan ini? (nama pemesan, instansi, atau panitia)"


# ---------- mengubah draf ----------
def apply_found(s: dict, found: dict) -> List[str]:
    d = s["draft"]
    warnings: List[str] = []
    if "product_code" in found and found["product_code"] != d.get("product_code"):
        if d.get("product_code"):  # ganti produk: data khusus produk lama dibuang
            d["material_code"] = d["sizes"] = d["custom_spec"] = d["pending_size"] = None
            if d.get("quantity_source") == "auto":
                d["quantity"] = None
        d["product_code"] = found["product_code"]
    # ukuran tanpa jumlah, misalnya "1 kaos s" atau "ukuran xl"
    if "single_size" in found:
        qty = found.get("quantity") or d.get("quantity")
        if qty:
            found["sizes"] = {found["single_size"]: qty}
            found.setdefault("quantity", qty)
            d["pending_size"] = None
        else:
            d["pending_size"] = found["single_size"]
    elif d.get("pending_size") and "quantity" in found and "sizes" not in found:
        found["sizes"] = {d["pending_size"]: found["quantity"]}
        d["pending_size"] = None
    for k in ("material_code", "customer_name", "deadline", "notes"):
        if k in found:
            d[k] = found[k]
    if "custom_spec" in found:
        d["custom_spec"] = found["custom_spec"]
    if "quantity" in found:
        d["quantity"] = found["quantity"]
        d["quantity_source"] = "explicit"
    if "sizes" in found:
        d["sizes"] = found["sizes"]
        if d.get("quantity_source") != "explicit" or not d.get("quantity"):
            d["quantity"] = sum(found["sizes"].values())
            d["quantity_source"] = "auto"
    # pastikan ukuran sesuai produk
    p = kb.get_product(d.get("product_code"))
    if p and d.get("sizes"):
        if p["size_mode"] != "chart":
            d["sizes"] = None
        else:
            ok, w = kb.validate_sizes(p, d["sizes"])
            warnings += w
            d["sizes"] = ok or None
            if d["sizes"] and d.get("quantity_source") == "auto":
                d["quantity"] = sum(d["sizes"].values())
            elif not d["sizes"] and d.get("quantity_source") == "auto":
                d["quantity"] = None
    return warnings


# ---------- respons ----------
def payload(s: dict, reply: str, intent: str, conf: float = 1.0, warnings: Optional[List[str]] = None,
            extra: Optional[dict] = None) -> dict:
    d = s["draft"]
    miss = missing_fields(d) if s["state"] in ("mengumpulkan_data", "menunggu_persetujuan") else []
    if warnings:  # peringatan juga ditampilkan ke pelanggan
        reply = "Catatan: %s\n\n%s" % (" ".join(warnings), reply)
    out = {
        "reply": reply, "intent": intent, "state": s["state"], "confidence": round(conf, 3),
        "draft": public_draft(d), "missing_fields": miss, "warnings": warnings or [],
        "ready_to_submit": s["state"] == "menunggu_persetujuan",
    }
    if extra:
        out.update(extra)
    return out


def continue_order(s: dict, intent: str, conf: float, warnings: List[str], intro: str = "") -> dict:
    d = s["draft"]
    mism = size_mismatch(d)
    miss = missing_fields(d)
    if mism:
        s["state"], s["asking"] = "mengumpulkan_data", "sizes"
        reply = "%s Kirim ulang jumlah atau pembagian ukurannya ya." % mism
        return payload(s, intro + reply, intent, conf, warnings)
    if not miss:
        s["state"], s["asking"] = "menunggu_persetujuan", None
        return payload(s, intro + summary(d), intent, conf, warnings)
    s["state"], s["asking"] = "mengumpulkan_data", miss[0]
    return payload(s, intro + prompt_for(miss[0], d), intent, conf, warnings)


def save_draft(s: dict) -> dict:
    d = s["draft"]
    DRAFTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    n = 1
    if DRAFTS_PATH.exists():
        n = sum(1 for _ in open(DRAFTS_PATH, encoding="utf8")) + 1
    code = "DRF-%s-%04d" % (date.today().strftime("%Y%m%d"), n)
    record = {"order_code": code, "created_at": datetime.now().isoformat(timespec="seconds"),
              "source": "chatbot", "status": "draft", **public_draft(d), "raw_messages": s["raw"]}
    with open(DRAFTS_PATH, "a", encoding="utf8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    warn = None
    if DASHBOARD_URL:  # kirim ke dashboard jika sudah ada; kegagalan tidak menghapus draf
        try:
            req = urllib.request.Request(DASHBOARD_URL, data=json.dumps(record).encode("utf8"),
                                         headers={"Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(req, timeout=5)
        except Exception:
            warn = "Draf tersimpan di chatbot, tetapi belum terkirim ke dashboard."
    return {"code": code, "warning": warn}


# ---------- fungsi utama ----------
def handle(session_id: str, text: str) -> dict:
    s = get_session(session_id)
    text = (text or "").strip()
    if not text:
        return payload(s, "Pesannya kosong. Silakan ketik pertanyaan atau \"pesan\".", "tidak_jelas", 0.0)
    s["raw"].append(text)
    low = text.lower().strip(" .!")

    if low in CANCEL:
        SESSIONS[session_id] = new_session()
        return payload(SESSIONS[session_id], "Baik, pesanan dibatalkan. Ketik \"pesan\" kalau ingin membuat pesanan baru.", "batal")

    # tahap persetujuan
    if s["state"] == "menunggu_persetujuan":
        if low in YES or low.startswith("setuju"):
            res = save_draft(s)
            reply = ("Terima kasih! Pesananmu sudah dicatat sebagai draf dengan kode %s. Admin akan menghubungi untuk "
                     "konfirmasi harga dan DP minimal 60%%." % res["code"])
            d_public = public_draft(s["draft"])
            s["state"] = "selesai"
            out = payload(s, reply, "buat_pesanan", 1.0, [res["warning"]] if res["warning"] else [], {"order_code": res["code"]})
            out["draft"], out["ready_to_submit"] = d_public, False
            SESSIONS[session_id] = new_session()
            return out
        if low in CHANGE:
            s["state"], s["asking"] = "mengumpulkan_data", None
            return payload(s, "Bagian mana yang ingin diubah? Kirim data barunya, contoh: \"jumlah: 60\" atau \"tenggat: 25 Desember 2026\".", "buat_pesanan")

    active = s["state"] in ("mengumpulkan_data", "menunggu_persetujuan")
    found, warns = parse_message(text, s["draft"].get("product_code"), s["asking"])

    if active:
        # menyebut produk yang sama dengan pesanan berjalan bukan data baru
        info = {k: v for k, v in found.items() if not (k == "product_code" and v == s["draft"].get("product_code"))}
        if info:
            warns += apply_found(s, info)
            return continue_order(s, "buat_pesanan", 1.0, warns)
        conf = 0.0
        if not warns:
            intent, conf = predict_intent(text)
            maybe_log(text, intent, conf)
            if intent in kb.FAQ_INTENTS and conf >= THRESHOLD:
                cont = ""
                if s["state"] == "mengumpulkan_data":
                    miss = missing_fields(s["draft"])
                    cont = "\n\nLanjut ke pesanan: " + (prompt_for(miss[0], s["draft"]) if miss else "")
                return payload(s, kb.faq_answer(intent, text) + cont, intent, conf, warns)
        reply = "" if warns else "Maaf, saya belum menangkap jawabannya. "
        if s["asking"]:
            reply += prompt_for(s["asking"], s["draft"])
        return payload(s, reply, "tidak_jelas", conf, warns)

    # belum ada pesanan berjalan
    structured = len(re.findall(r"\b(?:nama|produk|bahan|jumlah|ukuran|tenggat|deadline)\s*[:=]", low)) >= 2
    intent, conf = predict_intent(text)
    if not structured:
        maybe_log(text, intent, conf)
    if structured or (intent == "buat_pesanan" and conf >= THRESHOLD):
        s["draft"] = {}
        warns += apply_found(s, found)
        intro = "Baik, saya bantu buat draf pesanan.\n"
        if not found:
            intro += ("Kamu bisa kirim sekaligus dengan format:\nNama: ...\nProduk: ...\nBahan: ...\n"
                      "Ukuran: S 10, M 20\nTenggat: 20 Desember 2026\natau jawab satu per satu. Ketik \"batal\" untuk berhenti.\n\n")
        else:
            intro += "\n"
        return continue_order(s, "buat_pesanan", 1.0 if structured else conf, warns, intro)
    if intent in kb.FAQ_INTENTS and conf >= THRESHOLD:
        return payload(s, kb.faq_answer(intent, text), intent, conf, warns)
    if intent == "lainnya" and conf >= THRESHOLD:
        return payload(s, kb.lainnya_reply(text), "lainnya", conf)
    return payload(s, kb.TIDAK_PAHAM, "tidak_jelas", conf)
