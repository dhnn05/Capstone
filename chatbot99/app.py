"""Server chatbot (FastAPI).

Jalankan:  uvicorn app:app --reload
Buka:      http://localhost:8000
Dokumentasi otomatis: http://localhost:8000/docs
"""
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

import engine

BASE = Path(__file__).parent
app = FastAPI(title="Chatbot Pemesanan Konveksi 99")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class Message(BaseModel):
    session_id: str
    text: str


@app.get("/")
def halaman_chat():
    return FileResponse(BASE / "chat.html")


@app.post("/chat")
def chat(msg: Message):
    return engine.handle(msg.session_id, msg.text)


@app.get("/drafts")
def lihat_draf():
    """Melihat semua draf pesanan yang tersimpan (berguna untuk demo dan pengecekan)."""
    with engine.DRAFT_LOCK:
        if not engine.DRAFTS_PATH.exists():
            return []
        with open(engine.DRAFTS_PATH, encoding="utf8") as f:
            return [json.loads(line) for line in f if line.strip()]


@app.post("/api/orders/draft")
def tiruan_endpoint_dashboard(data: dict):
    """Endpoint tiruan untuk menguji pengiriman ke dashboard (set DASHBOARD_URL ke alamat ini)."""
    return {"ok": True, "received": data.get("order_code")}


@app.get("/health")
def health():
    return {"status": "ok"}
