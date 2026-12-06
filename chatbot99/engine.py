"""Mesin percakapan: mengatur alur dari pesan masuk sampai draf pesanan tersimpan."""
import csv
import json
import os
import re
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Dict, List, Optional

import knowledge as kb
from dialogue import message_clauses, noncommittal, order_instruction, question_topic, social_message, update_instruction
from nlp import preprocess
from order_parser import WEEKDAYS, parse_date, parse_message, propose_partial_date
from train import load_model

BASE = Path(__file__).parent
DRAFTS_PATH = BASE / "data" / "drafts.jsonl"   # tempat draf pesanan disimpan
UNLABELED_PATH = BASE / "data" / "unlabeled.csv"  # pesan yang dijawab dengan keyakinan rendah (untuk ditinjau)
DASHBOARD_URL = os.environ.get("DASHBOARD_URL")  # opsional: alamat endpoint dashboard
THRESHOLD = 0.35                                 # ambang keyakinan model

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
    if conf >= 0.6:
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
    return {"state": None, "asking": None, "draft": {}, "raw": [], "topic_product": None,
            "faq_paused": False, "confirm_size": None, "confirm_deadline": None, "last_order_code": None}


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
        example = format_date((date.today() + timedelta(days=14)).strftime("%Y%m%d"))
        return f"Kapan pesanan dibutuhkan (tenggat)? Contoh: {example}."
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
    miss = missing_fields(d) if s["state"] in ACTIVE_STATES else []
    if warnings:  # peringatan juga ditampilkan ke pelanggan
        reply = "Catatan: %s\n\n%s" % (" ".join(warnings), reply)
    out = {
        "reply": reply, "intent": intent, "state": s["state"], "confidence": round(conf, 3),
        "draft": public_draft(d), "missing_fields": miss, "warnings": warnings or [],
        "ready_to_submit": s["state"] == "menunggu_persetujuan",
    }
    if s["confirm_size"]:
        out["size_confirmation_pending"] = True
    if s["confirm_deadline"]:
        out["date_confirmation_pending"] = True
    if s["faq_paused"] and s["state"] == "mengumpulkan_data":
        out["can_resume"] = True
    if extra:
        out.update(extra)
    return out


def continue_order(s: dict, intent: str, conf: float, warnings: List[str], intro: str = "") -> dict:
    s["faq_paused"] = False
    d = s["draft"]
    mism = size_mismatch(d)
    miss = missing_fields(d)
    if mism:
        s["state"], s["asking"] = "mengumpulkan_data", "sizes"
        remaining = d["quantity"] - sum(d["sizes"].values())
        if remaining > 0:
            reply = f"{mism} Masih kurang {remaining} pcs. Kirim ukuran sisanya atau tulis pembagian lengkapnya."
        else:
            reply = f"{mism} Kirim ulang jumlah atau pembagian ukurannya ya."
        return payload(s, intro + reply, intent, conf, warnings)
    if not miss:
        s["state"], s["asking"] = "menunggu_persetujuan", None
        return payload(s, intro + summary(d), intent, conf, warnings)
    s["state"], s["asking"] = "mengumpulkan_data", miss[0]
    return payload(s, intro + prompt_for(miss[0], d), intent, conf, warnings)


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
        context = s["topic_product"] or s["draft"].get("product_code")
        if intent == "tanya_dp" and re.search(r"\b(?:langsung bayar|bayar (?:sekarang|langsung))\b", preprocess(question)):
            reply = kb.answer_pay_now(s["last_order_code"])
        elif intent in kb.FAQ_INTENTS:
            reply = kb.faq_answer(intent, question, context)
        else:
            reply = "Bisa diperjelas pertanyaannya? Saya bisa bantu cek produk, bahan, ukuran, dan ketentuan pemesanan."
        if reply not in replies:
            replies.append(reply)
    return "\n\n".join(replies)


def group_message(text: str) -> tuple[str, list[tuple[str, str, float]]]:
    details, questions = [], []
    for clause in message_clauses(text):
        if social_message(clause):
            continue
        is_question, topic = question_topic(clause)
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
    _, intent, conf = questions[0]
    return payload(s, reply, intent, conf)


def confirm_order(s: dict, session_id: str) -> dict:
    res = save_draft(s)
    reply = (f"Terima kasih! Pesananmu sudah dicatat sebagai draf dengan kode {res['code']}. "
             f"Admin akan menghubungi untuk konfirmasi harga dan DP minimal {kb.DEPOSIT_PERCENT}%.")
    s["state"] = "selesai"
    result = payload(s, reply, "buat_pesanan", warnings=[res["warning"]] if res["warning"] else [],
                     extra={"order_code": res["code"]})
    SESSIONS[session_id] = new_session()
    SESSIONS[session_id]["last_order_code"] = res["code"]
    return result


def offer_deadline(s: dict, text: str) -> Optional[dict]:
    is_question, topic = question_topic(text)
    delivery_question = is_question and topic in {"tanya_pengiriman", "tanya_pengerjaan"}
    today = date.today()
    complete, warning = parse_date(text, today)
    if delivery_question and complete:
        proposed = complete
    elif complete or warning:
        # Tanggal lengkap yang dikirim sebagai detail draf diproses oleh parser utama.
        if delivery_question and warning:
            s["confirm_deadline"] = None
            return payload(s, warning, topic)
        return None
    elif delivery_question or not is_question:
        proposed, warning = propose_partial_date(text, today)
    else:
        return None
    if warning:
        s["confirm_deadline"] = None
        return payload(s, warning, topic or "buat_pesanan", 1.0)
    if not proposed:
        return None
    s["confirm_deadline"] = proposed
    weekday = WEEKDAYS[date(int(proposed[:4]), int(proposed[4:6]), int(proposed[6:])).weekday()].capitalize()
    formatted = f"{weekday}, {format_date(proposed)}"
    reply = (f"Maksudnya {formatted}, Kak? Balas ‘ya’ untuk mencatatnya sebagai tenggat draf. "
             "Admin tetap perlu mengonfirmasi jadwal pengerjaan dan pengiriman.")
    return payload(s, reply, topic or "buat_pesanan")


def update_order(s: dict, found: dict, warns: list[str], details: str,
                 questions: list[tuple[str, str, float]], intro: str = "") -> dict:
    d = s["draft"]
    s["confirm_size"] = None
    s["confirm_deadline"] = None
    size = found.get("single_size")
    qty = found.get("quantity") or d.get("quantity")
    size_only = size and not found.get("quantity") and not re.search(r"\b(?:semua(?:nya)?|seluruhnya)\b", preprocess(details))
    current_size = d.get("sizes")
    if (qty and current_size and found.get("sizes") and d.get("quantity_source") == "explicit"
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
        intro += f"Saya catat {sizes}.\n\n"
    return continue_order(s, "buat_pesanan", 1.0, warns, intro)


def handle(session_id: str, text: str) -> dict:
    with SESSION_LOCKS[hash(session_id) % len(SESSION_LOCKS)]:
        return handle_message(session_id, text)


def handle_message(session_id: str, text: str) -> dict:
    s = get_session(session_id)
    text = (text or "").strip()
    if not text:
        return payload(s, "Pesannya kosong. Silakan ketik pertanyaan atau ‘pesan’.", "tidak_jelas", 0.0)
    s["raw"].append(text)
    command = re.sub(r"(?:\s+(?:ya|kak|admin|aja|saja))+$", "", preprocess(text))
    if "?" in text:
        command = ""

    if command in CANCEL:
        SESSIONS[session_id] = new_session()
        SESSIONS[session_id]["last_order_code"] = s["last_order_code"]
        return payload(SESSIONS[session_id], "Baik, draf dibatalkan. Ketik ‘pesan’ jika ingin mulai lagi.", "batal")

    active = s["state"] in ACTIVE_STATES
    confirmation = s["confirm_size"]
    deadline = s["confirm_deadline"]
    if deadline and command in YES - {"lanjut"}:
        _, warning = parse_date(deadline, date.today())
        if warning:
            s["confirm_deadline"] = None
            return payload(s, warning, "buat_pesanan")
        return update_order(s, {"deadline": deadline}, [], text, [], f"Saya catat tenggat {format_date(deadline)}.\n\n")
    if deadline and command in CHANGE:
        s["confirm_deadline"] = None
        return payload(s, prompt_for("deadline", s["draft"]), "buat_pesanan")
    if confirmation and command in YES - {"lanjut"}:
        sizes = {confirmation["size"]: confirmation["quantity"]}
        return update_order(s, {"sizes": sizes}, [], text, [])
    if confirmation and command in CHANGE:
        s["confirm_size"] = None
        s["asking"] = "sizes"
        return payload(s, prompt_for("sizes", s["draft"]), "buat_pesanan")
    if s["state"] == "menunggu_persetujuan" and command in YES - {"lanjut"}:
        return confirm_order(s, session_id)
    if active and command == "lanjut":
        if deadline:
            return payload(s, f"Catat {format_date(deadline)} sebagai tenggat? Balas ‘ya’ atau kirim tanggal lain.", "buat_pesanan")
        if confirmation:
            return payload(s, f"Semua {confirmation['quantity']} pcs ukuran {confirmation['size']}?",
                           "buat_pesanan")
        s["topic_product"] = s["draft"].get("product_code")
        return continue_order(s, "buat_pesanan", 1.0, [])
    if active and command in CHANGE:
        s["state"], s["asking"] = "mengumpulkan_data", None
        return payload(s, "Bagian mana yang ingin diubah? Contoh ‘jumlah: 60’ atau ‘ganti ke jersey’.", "buat_pesanan")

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
    if active and s["asking"] == "deadline" and len(message_clauses(text)) == 1:
        proposal = offer_deadline(s, text)
        if proposal:
            return proposal

    details, questions = group_message(text)
    if not details:
        return faq_response(s, questions) if questions else payload(s, kb.lainnya_reply(text), "lainnya")

    d = s["draft"]
    product = d.get("product_code")
    found, warns = parse_message(details, product, s["asking"], today=date.today())
    explicit_update = update_instruction(details)
    start = order_instruction(details)
    product_field = bool(re.search(r"\bproduk\s*[:=]", details, re.I))

    if active and product and found.get("product_code", product) != product and not (explicit_update or start or product_field):
        if questions:
            return faq_response(s, questions)
        proposed = kb.get_product(found["product_code"])["name"]
        return payload(s, f"Kamu ingin bertanya tentang {proposed} atau mengganti produk di draf? "
                       f"Balas ‘ganti ke {proposed}’ untuk mengubahnya.", "tidak_jelas", 0.0)

    # Menyebut produk draf tanpa detail lain tidak mengisi data baru.
    if active and found.get("product_code") == product and not explicit_update:
        found.pop("product_code", None)

    if active and (found or warns):
        return update_order(s, found, warns, details, questions)
    if active and explicit_update and not questions:
        return payload(s, "Bagian mana yang ingin diubah? Sebutkan nilai lengkapnya, misalnya ‘ganti ke jersey’ atau ‘jumlah: 20’.",
                       "buat_pesanan")

    structured = len(re.findall(r"\b(?:nama|produk|bahan|jumlah|ukuran|tenggat|deadline)\s*[:=]", details, re.I)) >= 2
    intent, conf = ("buat_pesanan", 1.0) if start or structured else predict_intent(details)
    if not (start or structured):
        maybe_log(details, intent, conf)
    if not active and (start or structured or (intent == "buat_pesanan" and conf >= THRESHOLD)):
        s["draft"] = {}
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
