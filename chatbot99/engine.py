"""Mesin percakapan: mengatur alur dari pesan masuk sampai draf pesanan tersimpan."""
import csv
import json
import os
import re
import urllib.request
from urllib.parse import quote, urlencode
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Dict, List, Optional

import knowledge as kb
from dialogue import (
    CONSULT_FIRST, draft_total_question, message_clauses, noncommittal, order_instruction,
    question_topic, size_add_denial, size_add_inquiry, size_add_instruction, social_message, update_instruction,
)
from nlp import preprocess
from order_parser import COUNT_TOKEN, KEYS, UNIT_TOKEN, WEEKDAYS, parse_date, parse_message, parse_sizes, propose_partial_date
from train import load_model

BASE = Path(__file__).parent
DRAFTS_PATH = BASE / "data" / "drafts.jsonl"   # tempat draf pesanan disimpan
UNLABELED_PATH = BASE / "data" / "unlabeled.csv"  # pesan yang dijawab dengan keyakinan rendah (untuk ditinjau)
DASHBOARD_URL = os.environ.get("DASHBOARD_URL")  # opsional: alamat endpoint dashboard
THRESHOLD = 0.35                                 # ambang keyakinan model
ADMIN_WHATSAPP = "https://wa.me/6281804259638"
HANDOFF_REASONS = {
    "desain": ("Kirim desain via WhatsApp", "Saya ingin konsultasi atau mengirim desain custom."),
    "pembayaran": ("Tanya pembayaran via WhatsApp", "Saya ingin mendapat instruksi pembayaran."),
    "admin": ("Hubungi admin via WhatsApp", "Saya ingin berkonsultasi dengan admin."),
    "pesanan": ("Lanjut ke WhatsApp admin", "Saya ingin melanjutkan konsultasi desain dan pembayaran."),
}
FAQ_HANDOFF = {"tanya_desain": "desain", "tanya_dp": "pembayaran", "tanya_admin": "admin"}

SESSIONS: Dict[str, dict] = {}
_MODEL = None
MODEL_LOCK = Lock()
DRAFT_LOCK = Lock()
LOG_LOCK = Lock()
SESSION_LOCKS = [Lock() for _ in range(32)]

CANCEL = {"batal", "cancel", "reset", "ulang", "batalkan pesanan", "batal pesan", "batal saja"}
YES = {"setuju", "ya", "iya", "ok", "oke", "sesuai", "benar", "lanjut", "siap", "yes", "y", "betul"}
CHANGE = {"ubah", "edit", "ganti", "revisi", "koreksi", "salah", "tidak", "belum sesuai", "tidak sesuai"}
ACTIVE_STATES = {"mengumpulkan_data", "menunggu_persetujuan"}
ORDER_FIELDS = ("customer_name", "deadline", "pickup_time")
ADD_PRODUCT = re.compile(r"^(?:(?:kak|tolong|saya|mau|ingin)\s+)*tambah(?:kan)?\s+produk(?:\s|$)")
SELECT_PRODUCT = re.compile(r"^(ubah|edit|pilih|hapus)\s+produk\s+(\d+)$")
PRODUCT_LEAD = rf"(?:(?:pesan|tambah(?:kan)?)\s+|produk\s*[:=]\s*)?(?:(?:{COUNT_TOKEN})\s+(?:(?:{UNIT_TOKEN})\s+)?)?(?:{kb.all_alias_pattern()})"
ITEM_BOUNDARY = re.compile(rf"(?:\s+(?:dan|serta|plus|sekalian)\s+|[,+;\n]\s*)(?={PRODUCT_LEAD})", re.I)
PRODUCT_LABEL = re.compile(r"\bproduk\s*[:=]", re.I)

FIELD_LABEL = {"product_code": "produk", "material_code": "bahan", "sizes": "ukuran", "quantity": "jumlah",
               "custom_spec": "ukuran custom", "deadline": "tenggat", "customer_name": "nama pemesan"}


def _model():
    global _MODEL
    with MODEL_LOCK:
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
    if UNLABELED_PATH is None or conf >= 0.6:
        return
    with LOG_LOCK:
        new = not UNLABELED_PATH.exists()
        UNLABELED_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(UNLABELED_PATH, "a", newline="", encoding="utf8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["text", "tebakan_bot", "keyakinan", "intent_yang_benar"])
            w.writerow([text, intent, round(conf, 3), ""])


def new_session() -> dict:
    return {"state": None, "asking": None, "draft": {}, "item_index": 0, "raw": [], "topic_product": None,
            "faq_paused": False, "faq_topic": None, "confirm_size": None, "confirm_deadline": None,
            "confirm_addition": None, "last_order_code": None, "last_confirmation": None,
            "response_handoff": None}


def get_session(sid: str) -> dict:
    return SESSIONS.setdefault(sid, new_session())


def admin_handoff(reason: str, code: Optional[str] = None, order_summary: Optional[str] = None) -> dict:
    label, topic = HANDOFF_REASONS[reason]
    message = "Halo Admin Konveksi 99. " + topic
    if code:
        message += "\n\nKode pesanan: " + code
    if order_summary:
        message += "\n\n" + order_summary
    return {"reason": reason, "label": label,
            "url": ADMIN_WHATSAPP + "?" + urlencode({"text": message}, quote_via=quote)}


# ---------- bantuan draf ----------
def active_item(s: dict) -> dict:
    items = s["draft"].get("items")
    return items[s["item_index"]] if items else {}


def missing_item_fields(d: dict) -> List[str]:
    p = kb.get_product(d.get("product_code"))
    if not p:
        return ["product_code"]
    m = []
    if p["materials"] and not d.get("material_code"):
        m.append("material_code")
    if p["size_mode"] == "chart" and not d.get("sizes"):
        m.append("quantity" if d.get("pending_size") else "sizes")
    if size_mismatch(d):
        m.insert(0, "sizes")
    if p["size_mode"] in ("none", "custom") and not d.get("quantity"):
        m.append("quantity")
    if p["size_mode"] == "custom" and not d.get("custom_spec"):
        m.append("custom_spec")
    return m


def missing_fields(s: dict) -> List[str]:
    return missing_item_fields(active_item(s)) + [
        field for field in ("deadline", "customer_name") if not s["draft"].get(field)
    ]


def size_mismatch(d: dict) -> Optional[str]:
    if d.get("sizes") and d.get("quantity"):
        total = sum(d["sizes"].values())
        if total != d["quantity"]:
            return "Total ukuran (%d) tidak sama dengan jumlah (%d)." % (total, d["quantity"])
    return None


def public_item(d: dict) -> dict:
    p = kb.get_product(d.get("product_code"))
    mode = p["size_mode"] if p else None
    return {
        "product_code": d.get("product_code"),
        "material_code": d.get("material_code"),
        "color_name": d.get("color_name"),
        "quantity": d.get("quantity"),
        "size_mode": mode,
        "size_chart_id": p["size_chart"] if p else None,
        "sizes": d.get("sizes") if mode == "chart" else None,
        "custom_spec": d.get("custom_spec") if mode == "custom" else None,
        "notes": d.get("notes"),
        "unit_price_estimate": None,
    }


def public_draft(d: dict) -> Optional[dict]:
    if not d:
        return None
    return {**{field: d.get(field) for field in ORDER_FIELDS},
            "items": [public_item(item) for item in d.get("items", [])], "total_estimate": None}


def format_date(yyyymmdd: str) -> str:
    bulan = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
             "September", "Oktober", "November", "Desember"]
    return "%d %s %s" % (int(yyyymmdd[6:]), bulan[int(yyyymmdd[4:6]) - 1], yyyymmdd[:4])


def summary(d: dict) -> str:
    pickup = format_date(d["deadline"])
    if d.get("pickup_time"):
        pickup += " pukul " + d["pickup_time"] + " WIB"
    lines = ["Ringkasan pesanan:", f"- Atas nama: {d['customer_name']}", f"- Target pengambilan: {pickup}"]
    for number, item in enumerate(d["items"], 1):
        product = kb.get_product(item["product_code"])
        lines.extend(["", f"{number}. {product['name']}", f"- Jumlah: {item['quantity']} pcs"])
        material = kb.material_name(product, item["material_code"])
        if material:
            lines.append(f"- Bahan: {material}")
        if item["sizes"]:
            lines.append("- Jumlah per ukuran: " + kb.sizes_text(item["sizes"]))
        if item["custom_spec"]:
            spec = item["custom_spec"]
            dimensions = " x ".join(f"{spec[key]:g}".replace(".", ",") for key in ("width_cm", "height_cm"))
            lines.append(f"- Ukuran custom: {dimensions} cm")
        if item["color_name"]:
            lines.append(f"- Warna: {item['color_name']}")
        if item["notes"]:
            lines.append(f"- Catatan: {item['notes']}")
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
        example = format_date((date.today() + timedelta(days=14)).strftime("%Y%m%d"))
        return f"Kapan pesanan dibutuhkan untuk pengambilan (tenggat)? Contoh: {example} pukul 15:00 WIB. Jam boleh menyusul."
    return "Atas nama siapa pesanan ini? (nama pemesan, instansi, atau panitia)"


# ---------- mengubah draf ----------
def apply_found(s: dict, found: dict) -> List[str]:
    order = s["draft"]
    d = active_item(s)
    warnings: List[str] = []
    if "product_code" in found and found["product_code"] != d.get("product_code"):
        if d.get("product_code"):  # ganti produk: data khusus produk lama dibuang
            d["material_code"] = d["sizes"] = d["custom_spec"] = d["pending_size"] = d["color_name"] = None
            if d.get("quantity_source") == "auto":
                d["quantity"] = None
        d["product_code"] = found["product_code"]
    # ukuran tanpa jumlah, misalnya "1 kaos s" atau "ukuran xl"
    if "single_size" in found:
        qty = found.get("quantity") or d.get("quantity")
        if qty:
            found["sizes"] = {found["single_size"]: qty}
            d["pending_size"] = None
        else:
            d["pending_size"] = found["single_size"]
    elif d.get("pending_size") and "quantity" in found and "sizes" not in found:
        found["sizes"] = {d["pending_size"]: found["quantity"]}
        d["pending_size"] = None
    if "deadline" in found and order.get("deadline") and order["deadline"] != found["deadline"]:
        order.pop("pickup_time", None)
    for key in ORDER_FIELDS:
        if key in found:
            order[key] = found[key]
    for k in ("material_code", "color_name", "notes"):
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
    active = s["state"] in ACTIVE_STATES
    miss = missing_fields(s) if active else []
    if warnings:  # peringatan juga ditampilkan ke pelanggan
        reply = "Catatan: %s\n\n%s" % (" ".join(warnings), reply)
    out = {
        "reply": reply, "intent": intent, "state": s["state"], "confidence": round(conf, 3),
        "draft": public_draft(d), "missing_fields": miss, "warnings": warnings or [],
        "ready_to_submit": (
            s["state"] == "menunggu_persetujuan"
            and not (s["confirm_deadline"] or s["confirm_addition"] or s["confirm_size"])
        ),
    }
    if s["confirm_size"]:
        out["size_confirmation_pending"] = True
    if s["confirm_deadline"]:
        out["date_confirmation_pending"] = True
    if s["confirm_addition"]:
        out["size_addition_pending"] = True
    if s["faq_paused"] and s["state"] == "mengumpulkan_data":
        out["can_resume"] = True
    if active:
        out["active_item_index"] = s["item_index"]
    if s["response_handoff"]:
        saved = s["last_confirmation"] if not active else None
        out["handoff"] = admin_handoff(s["response_handoff"], saved and saved["order_code"], saved and saved["order_summary"])
    if extra:
        out.update(extra)
    return out


def continue_order(s: dict, intent: str, conf: float, warnings: List[str], intro: str = "") -> dict:
    s["faq_paused"] = False
    order = s["draft"]
    if not missing_item_fields(active_item(s)):
        for index, item in enumerate(order["items"]):
            if missing_item_fields(item):
                s["item_index"] = index
                break
    d = active_item(s)
    s["topic_product"] = d.get("product_code")
    mism = size_mismatch(d)
    miss = missing_fields(s)
    item_prompt = ""
    if len(order["items"]) > 1 and missing_item_fields(d):
        product = kb.get_product(d.get("product_code"))
        name = " — " + product["name"] if product else ""
        item_prompt = f"Produk {s['item_index'] + 1}{name}\n"
    if mism:
        s["state"], s["asking"] = "mengumpulkan_data", "sizes"
        remaining = d["quantity"] - sum(d["sizes"].values())
        if remaining > 0:
            reply = f"{mism} Masih kurang {remaining} pcs. Kirim ukuran sisanya atau tulis pembagian lengkapnya."
        else:
            reply = f"{mism} Kirim ulang jumlah atau pembagian ukurannya ya."
        return payload(s, intro + item_prompt + reply, intent, conf, warnings)
    if not miss:
        s["state"], s["asking"] = "menunggu_persetujuan", None
        order_summary = summary(public_draft(order))
        review = ("\n\nSudah sesuai? Pilih Setuju untuk menyimpan dan lanjut ke WhatsApp, "
                  "Tambah produk untuk melanjutkan belanja, atau Ubah untuk mengoreksi.")
        return payload(s, intro + order_summary + review, intent, conf, warnings, {"order_summary": order_summary})
    s["state"], s["asking"] = "mengumpulkan_data", miss[0]
    if miss[0] == "deadline" and s["confirm_deadline"]:
        return payload(s, intro.strip(), intent, conf, warnings)
    return payload(s, intro + item_prompt + prompt_for(miss[0], d), intent, conf, warnings)


def save_draft(s: dict) -> dict:
    d = s["draft"]
    with DRAFT_LOCK:
        DRAFTS_PATH.parent.mkdir(parents=True, exist_ok=True)
        n = 1
        if DRAFTS_PATH.exists():
            with open(DRAFTS_PATH, encoding="utf8") as draft_file:
                n += sum(1 for _ in draft_file)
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
def answer_questions(s: dict, questions: list[tuple[str, str, float]]) -> str:
    replies = []
    for question, intent, _ in questions:
        p, _ = kb.find_product(question)
        if p and intent != "tanya_produk" and intent in kb.FAQ_INTENTS:
            s["topic_product"] = p["code"]
        if intent in kb.FAQ_INTENTS:
            s["faq_topic"] = intent
        if intent in FAQ_HANDOFF:
            reason = FAQ_HANDOFF[intent]
            if s["response_handoff"] and s["response_handoff"] != reason:
                reason = "pesanan"
            s["response_handoff"] = reason
        context = s["topic_product"] or active_item(s).get("product_code")
        if intent == "tanya_total_draf":
            items = s["draft"].get("items", [])
            if len(items) > 1:
                counts = [item.get("quantity") for item in items]
                reply = (f"Total untuk {len(items)} produk adalah {sum(counts)} pcs." if all(counts)
                         else "Masih ada produk yang jumlahnya belum tercatat. " + explain_order_total(active_item(s)))
            else:
                reply = explain_order_total(active_item(s))
        elif intent in {"tanya_pengiriman", "tanya_pengerjaan"}:
            target = re.search(r"\b(?:kirim\w*|dikirim|tiba|sampai|ambil|diambil|pickup|pick up|selesai|jadi|ready|dibutuhkan)\b", preprocess(question))
            date_reply = date_guidance(s, question) if target and not re.search(r"\b(?:ongkir|biaya|tarif)\b", preprocess(question)) else None
            reply = date_reply or kb.faq_answer(intent, question, context)
        elif intent == "tanya_dp" and re.search(r"\b(?:langsung bayar|bayar (?:sekarang|langsung))\b", preprocess(question)):
            reply = kb.answer_pay_now(s["last_order_code"])
        elif intent in kb.FAQ_INTENTS:
            reply = kb.faq_answer(intent, question, context)
        else:
            reply = "Bisa diperjelas pertanyaannya? Saya bisa bantu cek produk, bahan, ukuran, dan ketentuan pemesanan."
        if reply not in replies:
            replies.append(reply)
    return "\n\n".join(replies)


def explain_order_total(d: dict) -> str:
    sizes = d.get("sizes")
    quantity = d.get("quantity")
    if not sizes:
        return f"Total yang tercatat di draf sekarang {quantity} pcs." if quantity else "Draf ini belum memiliki jumlah. Kamu bisa kirim pembagian ukurannya."
    size_total = sum(sizes.values())
    breakdown = " + ".join(f"{size} {n}" for size, n in sizes.items())
    if quantity and size_total != quantity:
        return (f"Rincian {breakdown} berjumlah {size_total} pcs. Total yang tertulis di draf masih {quantity} pcs. "
                f"Kalau rincian ukurannya sudah benar, balas ‘jumlah: {size_total}’ untuk menyesuaikan total.")
    return f"Betul, {breakdown} = {size_total} pcs. Total draf sekarang {size_total} pcs."


def group_message(text: str, s: dict) -> tuple[str, list[tuple[str, str, float]]]:
    details, questions = [], []
    for clause in message_clauses(text):
        if social_message(clause):
            continue
        is_question, topic = question_topic(clause)
        norm = preprocess(clause)
        total_follow_up = (
            bool(questions) and questions[-1][1] == "tanya_total_draf"
            and bool(re.fullmatch(r"(?:(?:tapi|kan|jadi|harusnya|bukannya)\s+)+\d+(?:\s+(?:pcs|buah|kan|kak|ya))*", norm))
        )
        if s["state"] in ACTIVE_STATES and (draft_total_question(clause) or total_follow_up):
            is_question, topic = True, "tanya_total_draf"
        elif s["faq_topic"] in {"tanya_dp", "tanya_cara_order"} and re.search(r"\b(?:kenapa|mengapa|kok|alasan)\b", norm):
            percent = re.search(r"\b" + str(kb.DEPOSIT_PERCENT) + r"\s*(?:%|persen\b)", clause, re.I)
            if percent or re.search(r"\b(?:segitu|sebesar itu)\b", norm):
                is_question, topic = True, "tanya_dp"
        if not topic and is_question:
            # Pertanyaan lanjutan seperti "kalau M?" merujuk ke ukuran produk yang sudah dibahas.
            if re.fullmatch(r"(?:kalau|kalo)\s+(?:xs|s|m|l|xl|xxl|xxxl|xxxxl|[234]xl)", preprocess(clause)):
                topic = "tanya_ukuran"
        if is_question:
            if topic:
                questions.append((clause, topic, 1.0))
                continue
            intent, conf = predict_intent(clause)
            maybe_log(clause, intent, conf)
            questions.append((clause, intent if intent in kb.FAQ_INTENTS and conf >= THRESHOLD else "tidak_jelas", conf))
        elif noncommittal(clause):
            questions.append((clause, "tidak_jelas", 0.0))
        else:
            details.append(clause)
    return "\n".join(details), questions


def faq_response(s: dict, questions: list[tuple[str, str, float]]) -> dict:
    reply = answer_questions(s, questions)
    if s["state"] == "mengumpulkan_data" and not s["faq_paused"]:
        reply += "\n\nLanjut ke pesanan kapan saja dengan mengetik ‘lanjut’ atau langsung mengirim detailnya."
        s["faq_paused"] = True
    if s["state"] == "menunggu_persetujuan":
        s["faq_paused"] = True
    _, intent, conf = questions[0]
    return payload(s, reply, intent, conf)


def confirm_order(s: dict, session_id: str, order_saver=None) -> dict:
    draft = public_draft(s["draft"])
    order_summary = summary(draft)
    res = order_saver({**draft, "order_summary": order_summary}) if order_saver else save_draft(s)
    reply = (f"Terima kasih! Pesananmu sudah dicatat sebagai draf dengan kode {res['code']}. "
             f"Lanjut lewat WhatsApp untuk membahas desain, harga, jadwal, dan DP minimal {kb.DEPOSIT_PERCENT}%.")
    s["state"] = "selesai"
    extra = {"order_code": res["code"], "order_summary": order_summary,
             "handoff": admin_handoff("pesanan", res["code"], order_summary)}
    if "tracking_token" in res:
        extra.update(tracking_token=res["tracking_token"], order_status="draft", handoff_links={
            reason: admin_handoff(reason, res["code"], order_summary)["url"] for reason in ("desain", "pembayaran")
        })
    result = payload(s, reply, "buat_pesanan", warnings=[res["warning"]] if res["warning"] else [],
                     extra=extra)
    SESSIONS[session_id] = new_session()
    SESSIONS[session_id]["last_order_code"] = res["code"]
    SESSIONS[session_id]["last_confirmation"] = result
    return result


def date_guidance(s: dict, text: str) -> Optional[str]:
    today = date.today()
    proposed, warning = parse_date(text, today)
    if not (proposed or warning):
        proposed, warning = propose_partial_date(text, today)
    if warning:
        s["confirm_deadline"] = None
        return warning
    if not proposed:
        return None
    weekday = WEEKDAYS[date(int(proposed[:4]), int(proposed[4:6]), int(proposed[6:])).weekday()].capitalize()
    formatted = f"{weekday}, {format_date(proposed)}"
    if s["state"] not in ACTIVE_STATES:
        return f"Tanggal yang dimaksud {formatted}. Admin perlu mengonfirmasi jadwal pengerjaan dan pengiriman."
    s["confirm_deadline"] = proposed
    return (f"Maksudnya {formatted}, Kak? Balas ‘ya’ untuk mencatatnya sebagai tenggat draf. "
            "Admin tetap perlu mengonfirmasi jadwal pengerjaan dan pengiriman.")


def update_order(s: dict, found: dict, warns: list[str], details: str,
                 questions: list[tuple[str, str, float]], intro: str = "", *, add_sizes: bool = False) -> dict:
    d = active_item(s)
    s["confirm_size"] = None
    s["confirm_deadline"] = None
    s["confirm_addition"] = None
    size = found.get("single_size")
    qty = found.get("quantity") or d.get("quantity")
    size_only = size and not found.get("quantity") and not re.search(r"\b(?:semua(?:nya)?|seluruhnya)\b", preprocess(details))
    current_size = d.get("sizes")
    if add_sizes:
        product_code = d.get("product_code")
        product = kb.get_product(product_code)
        if not product or product["size_mode"] != "chart":
            return payload(s, "Kirim jumlah akhir yang kamu inginkan, misalnya ‘jumlah: 12’.", "buat_pesanan")
        if found.get("product_code", product_code) != product_code:
            return payload(s, "Untuk menambahkan jenis lain ke pesanan ini, ketik ‘tambah produk’ diikuti nama produknya.", "buat_pesanan")
        additions, invalid = kb.validate_sizes(product, found.get("sizes", {}))
        if not additions or invalid:
            return payload(s, "Sebutkan ukuran dan jumlah yang akan ditambahkan, misalnya ‘tambah XL 2’.", "buat_pesanan", warnings=warns + invalid)
        combined = dict(current_size or {})
        for label, amount in additions.items():
            combined[label] = combined.get(label, 0) + amount
        found["sizes"] = combined
        if d.get("quantity_source") == "explicit" and d.get("quantity") and "quantity" not in found:
            found["quantity"] = d["quantity"] + sum(additions.values())
    elif (qty and current_size and found.get("sizes") and d.get("quantity_source") == "explicit"
            and qty == d["quantity"] and found.get("product_code", d.get("product_code")) == d.get("product_code")
            and sum(current_size.values()) < qty and sum(found["sizes"].values()) < qty
            and not re.search(r"\b(?:ubah|ganti|ulang|revisi)\b", preprocess(details))):
        found["sizes"] = {**current_size, **found["sizes"]}
    if qty and qty > 1 and size_only and current_size != {size: qty}:
        p = kb.get_product(found.get("product_code") or d.get("product_code"))
        if p and size not in p["allowed_sizes"]:
            _, invalid = kb.validate_sizes(p, {size: qty})
            return continue_order(s, "buat_pesanan", 1.0, warns + invalid, intro)
        del found["single_size"]
        warns += apply_found(s, found)
        s["topic_product"] = d.get("product_code")
        s["state"], s["asking"] = "mengumpulkan_data", "sizes"
        s["confirm_size"] = {"size": size, "quantity": qty}
        opening = answer_questions(s, questions) + "\n\n" if questions else ""
        reply = f"{opening}{intro}Semua {qty} pcs ukuran {size}? Balas ya atau kirim jumlah per ukuran."
        return payload(s, reply, "buat_pesanan", warnings=warns)

    warns += apply_found(s, found)
    s["topic_product"] = d.get("product_code")
    if questions:
        intro += answer_questions(s, questions) + "\n\n"
    if d.get("sizes") and any(key in found for key in ("sizes", "single_size")):
        sizes = ", ".join(f"{qty} pcs ukuran {size}" for size, qty in d["sizes"].items())
        total_label = "Total produk ini" if len(s["draft"]["items"]) > 1 else "Total draf"
        intro += f"Saya catat {sizes}. {total_label} {d['quantity']} pcs.\n\n"
    return continue_order(s, "buat_pesanan", 1.0, warns, intro)


def add_item(s: dict):
    items = s["draft"].setdefault("items", [])
    if not items or active_item(s).get("product_code"):
        items.append({})
        s["item_index"] = len(items) - 1


def item_command(s: dict, choice: re.Match) -> dict:
    items = s["draft"]["items"]
    action, number = choice.groups()
    index = int(number) - 1
    if not 0 <= index < len(items):
        return payload(s, f"Pilih nomor produk 1 sampai {len(items)}.", "buat_pesanan")
    s["confirm_size"] = s["confirm_deadline"] = s["confirm_addition"] = None
    s["item_index"] = index
    if action == "hapus":
        items.pop(index)
        if not items:
            items.append({})
        s["item_index"] = min(index, len(items) - 1)
        return continue_order(s, "buat_pesanan", 1.0, [], f"Produk {number} dihapus dari pesanan.\n\n")
    s["state"], s["asking"] = "mengumpulkan_data", None
    item = active_item(s)
    s["topic_product"] = item.get("product_code")
    if not s["topic_product"]:
        return continue_order(s, "buat_pesanan", 1.0, [])
    name = kb.get_product(s["topic_product"])["name"]
    return payload(s, f"Mengubah produk {number} — {name}. Ketik detail baru, misalnya ‘ukuran: M 5’ atau ‘warna: navy’.", "buat_pesanan")


def item_parts(details: str, choosing_product: bool) -> list[str]:
    labels = list(PRODUCT_LABEL.finditer(details))
    if len(labels) > 1:
        boundaries = [0, *(label.start() for label in labels[1:]), len(details)]
        parts = [details[start:end].strip(" \n,;") for start, end in zip(boundaries, boundaries[1:])]
    elif choosing_product or order_instruction(details) or size_add_instruction(details):
        parts = ITEM_BOUNDARY.split(details)
    else:
        return [details]
    return parts if len(parts) > 1 and all(kb.find_product(part)[0] for part in parts) else [details]


def collect_items(s: dict, parts: list[str], questions: list[tuple[str, str, float]], active: bool) -> dict:
    if not active:
        s["draft"], s["item_index"] = {}, 0
    first_index = s["item_index"]
    warnings = []
    for index, part in enumerate(parts):
        found, messages = parse_message(part, today=date.today())
        current = active_item(s)
        can_complete_current = (
            index == 0 and current.get("product_code") == found.get("product_code")
            and missing_item_fields(current) and not size_add_instruction(part)
        )
        if not can_complete_current:
            add_item(s)
        if index == 0:
            first_index = s["item_index"]
        warnings.extend(messages)
        warnings.extend(apply_found(s, found))
    s["item_index"] = first_index
    s["confirm_size"] = s["confirm_deadline"] = s["confirm_addition"] = None
    prefix = answer_questions(s, questions) + "\n\n" if questions else ""
    return continue_order(s, "buat_pesanan", 1.0, warnings, prefix + "Produk sudah dicatat dalam satu pesanan.\n\n")


def handle(session_id: str, text: str, order_saver=None) -> dict:
    with SESSION_LOCKS[hash(session_id) % len(SESSION_LOCKS)]:
        return handle_message(session_id, text, order_saver)


def handle_message(session_id: str, text: str, order_saver=None) -> dict:
    s = get_session(session_id)
    s["response_handoff"] = None
    text = (text or "").strip()
    if not text:
        return payload(s, "Pesannya kosong. Silakan ketik pertanyaan atau ‘pesan’.", "tidak_jelas", 0.0)
    if order_saver is None:
        s["raw"].append(text)
    command = re.sub(r"(?:\s+(?:ya|kak|admin|aja|saja))+$", "", preprocess(text))
    if "?" in text:
        command = ""

    if command in CANCEL:
        SESSIONS[session_id] = new_session()
        SESSIONS[session_id]["last_order_code"] = s["last_order_code"]
        SESSIONS[session_id]["last_confirmation"] = s["last_confirmation"]
        return payload(SESSIONS[session_id], "Baik, draf dibatalkan. Ketik ‘pesan’ jika ingin mulai lagi.", "batal")

    active = s["state"] in ACTIVE_STATES
    if order_saver and not active and s["last_confirmation"] and command in YES - {"lanjut"}:
        return s["last_confirmation"]
    if active and (choice := SELECT_PRODUCT.fullmatch(command)):
        return item_command(s, choice)
    addition = s["confirm_addition"]
    confirmation = s["confirm_size"]
    deadline = s["confirm_deadline"]
    if addition:
        s["confirm_addition"] = None
        if command in YES - {"lanjut"}:
            return update_order(s, {"sizes": addition}, [], text, [], add_sizes=True)
        if command in CHANGE:
            return payload(s, "Baik, jumlah tambahan tidak dimasukkan. " + explain_order_total(active_item(s)), "buat_pesanan")
    if deadline and command in YES - {"lanjut"}:
        _, warning = parse_date(deadline, date.today())
        if warning:
            s["confirm_deadline"] = None
            return payload(s, warning, "buat_pesanan")
        return update_order(s, {"deadline": deadline}, [], text, [], f"Saya catat tenggat {format_date(deadline)}.\n\n")
    if deadline and command in CHANGE:
        s["confirm_deadline"] = None
        return payload(s, prompt_for("deadline", active_item(s)), "buat_pesanan")
    if confirmation and command in YES - {"lanjut"}:
        sizes = {confirmation["size"]: confirmation["quantity"]}
        return update_order(s, {"sizes": sizes}, [], text, [])
    if confirmation and command in CHANGE:
        s["confirm_size"] = None
        s["asking"] = "sizes"
        return payload(s, prompt_for("sizes", active_item(s)), "buat_pesanan")
    if s["state"] == "menunggu_persetujuan" and command in YES - {"lanjut"}:
        if s["faq_paused"] and command != "setuju":
            return continue_order(s, "buat_pesanan", 1.0, [])
        return confirm_order(s, session_id, order_saver)
    if active and command == "lanjut":
        if deadline:
            return payload(s, f"Catat {format_date(deadline)} sebagai tenggat? Balas ‘ya’ atau kirim tanggal lain.", "buat_pesanan")
        if confirmation:
            return payload(s, f"Semua {confirmation['quantity']} pcs ukuran {confirmation['size']}?",
                           "buat_pesanan")
        return continue_order(s, "buat_pesanan", 1.0, [])
    if active and command in CHANGE:
        s["state"], s["asking"] = "mengumpulkan_data", None
        reply = "Bagian mana yang ingin diubah? Contoh ‘jumlah: 60’ atau ‘ganti ke jersey’."
        if len(s["draft"]["items"]) > 1:
            reply = ("Ketik ‘ubah produk 2’ untuk memilih produk yang akan dikoreksi, "
                     "atau ‘hapus produk 2’ untuk mengeluarkannya. Nama dan jadwal pengambilan berlaku untuk semua produk.")
        return payload(s, reply, "buat_pesanan")

    if active and size_add_denial(text) and not question_topic(text)[0] and len(message_clauses(text)) == 1:
        return payload(s, "Baik, jumlah tambahan tidak dimasukkan. " + explain_order_total(active_item(s)), "buat_pesanan")
    if CONSULT_FIRST.fullmatch(preprocess(text)):
        return payload(s, "Silakan, Kak. Mau tanya apa soal produk atau pemesanan?", "lainnya")
    if not active and command in {"belum tahu", "belum yakin", "tidak tahu", "bingung"}:
        reply = "Santai, Kak. Kalau belum tahu kebutuhannya, kita bisa mulai dari jenis produknya. Ketik ‘pesan’ kalau ingin buat draf sambil dibantu pilih bahan."
        return payload(s, reply, "lainnya")
    consulted_product = kb.get_product(s["topic_product"])
    if not active and consulted_product:
        material = kb.find_material(command, consulted_product)
        if material and command in material["aliases"]:
            return payload(s, kb.answer_bahan(text, consulted_product["code"]), "tanya_bahan")
        use_reply = re.match(r"^(?:buat|untuk|dipakai untuk)\s+(?:kegiatan|acara|luar ruangan|outdoor|indoor|harian|olahraga)\b", command)
        if use_reply and not re.search(r"\b(?:pesan|order|buatkan|\d+)\b", command):
            reply = (f"Untuk kebutuhan itu, admin bisa bantu memilih bahan {consulted_product['name']} dengan mempertimbangkan ketebalan, "
                     "kenyamanan, dan anggaran. Ketik ‘pesan’ kalau ingin mulai buat draf.")
            return payload(s, reply, "tanya_rekomendasi")
    if active and s["asking"] == "deadline":
        plain_date = re.fullmatch(
            rf"(?:(?:tenggatnya|untuk)\s+)?(?:hari ini|besok|lusa|(?:(?:hari\s+)?(?:{'|'.join(WEEKDAYS)})\s+)?tanggal\s+\d{{1,2}})"
            r"(?:\s+(?:kak|ya|admin|ini))*", preprocess(text),
        )
        if plain_date:
            reply = date_guidance(s, text)
            if reply:
                return payload(s, reply, "buat_pesanan")

    d = active_item(s)
    product = d.get("product_code")
    product_info = kb.get_product(product)
    if active and product_info and product_info["size_mode"] == "chart" and size_add_inquiry(text):
        _, topic = question_topic(text)
        if topic in {None, "tanya_ukuran"} and len(message_clauses(text)) == 1:
            mentioned, _ = kb.find_product(text)
            if mentioned and mentioned["code"] != product:
                return payload(s, f"Bisa. Ketik ‘tambah produk {mentioned['name']}’ untuk menambahkannya ke pesanan ini.", "buat_pesanan")
            portions = parse_sizes(text)
            sizes, invalid = kb.validate_sizes(product_info, portions)
            if not sizes or invalid or re.search(r"\batau\b", preprocess(text)):
                return payload(s, "Boleh. Sebutkan ukuran dan jumlah yang ingin ditambahkan, misalnya ‘tambah XL 2’.", "buat_pesanan", warnings=invalid)
            s["confirm_size"] = s["confirm_deadline"] = None
            s["confirm_addition"] = sizes
            proposed_total = (d.get("quantity") or 0) + sum(sizes.values())
            reply = f"Boleh, Kak. Kalau ditambahkan, totalnya jadi {proposed_total} pcs. Balas ‘ya’ untuk menambahkan {kb.sizes_text(sizes)} ke draf."
            return payload(s, reply, "buat_pesanan")

    details, questions = group_message(text, s)
    if not details:
        return faq_response(s, questions) if questions else payload(s, kb.lainnya_reply(text), "lainnya")

    parts = item_parts(details, active and s["asking"] == "product_code")
    if len(parts) > 1:
        return collect_items(s, parts, questions, active)
    found, warns = parse_message(details, product, s["asking"], today=date.today())
    explicit_update = update_instruction(details)
    start = order_instruction(details)
    product_field = bool(re.search(r"\bproduk\s*[:=]", details, re.I))
    add_sizes = size_add_instruction(details.splitlines()[0])
    new_product = found.get("product_code")
    add_product = ADD_PRODUCT.match(preprocess(details)) or (
        active and product and new_product and new_product != product and (add_sizes or start)
    )
    if add_product:
        if not active:
            s["draft"], s["item_index"] = {}, 0
        add_item(s)
        found, warns = parse_message(details, today=date.today())
        return update_order(s, found, warns, details, questions)

    if active and product and found.get("product_code", product) != product and not (explicit_update or start or product_field):
        if questions:
            return faq_response(s, questions)
        proposed = kb.get_product(found["product_code"])["name"]
        return payload(s, f"Kamu ingin bertanya tentang {proposed} atau mengganti produk di draf? "
                       f"Balas ‘ganti ke {proposed}’ untuk mengubahnya.", "tidak_jelas", 0.0)

    # Menyebut produk draf tanpa detail lain tidak mengisi data baru.
    if active and found.get("product_code") == product and not explicit_update:
        found.pop("product_code", None)

    if active and (found or warns or add_sizes):
        return update_order(s, found, warns, details, questions, add_sizes=add_sizes)
    if active and explicit_update and not questions:
        return payload(s, "Bagian mana yang ingin diubah? Sebutkan nilai lengkapnya, misalnya ‘ganti ke jersey’ atau ‘jumlah: 20’.",
                       "buat_pesanan")

    structured = len(re.findall(rf"\b(?:{KEYS})\s*[:=]", details, re.I)) >= 2
    intent, conf = ("buat_pesanan", 1.0) if start or structured else predict_intent(details)
    if not (start or structured):
        maybe_log(details, intent, conf)
    if not active and (start or structured or (intent == "buat_pesanan" and conf >= THRESHOLD)):
        s["draft"], s["item_index"] = {}, 0
        add_item(s)
        intro = "Baik, saya bantu buat draf pesanan.\n\n"
        return update_order(s, found, warns, details, questions, intro)
    if intent in kb.FAQ_INTENTS and conf >= THRESHOLD:
        questions.insert(0, (details, intent, conf))
    if questions:
        return faq_response(s, questions)
    if intent == "lainnya" and conf >= THRESHOLD:
        return payload(s, kb.lainnya_reply(text), intent, conf)
    if active and s["asking"]:
        return payload(s, "Bisa kirim detailnya lagi? " + prompt_for(s["asking"], d), "tidak_jelas", conf, warns)
    return payload(s, kb.TIDAK_PAHAM, "tidak_jelas", conf, warns)
