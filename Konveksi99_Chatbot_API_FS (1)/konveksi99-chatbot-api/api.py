"""API chatbot untuk dipanggil dari backend website Konveksi 99."""
from argparse import ArgumentParser
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from hmac import compare_digest
import os
from typing import Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
import uvicorn

import engine
from order_parser import WHATSAPP_PATTERN

WIB = timezone(timedelta(hours=7), name="WIB")
bearer = HTTPBearer(auto_error=False)


class ChatMessage(BaseModel):
    session_id: str = Field(min_length=1, max_length=150)
    text: str = Field(min_length=1, max_length=2500)


class CustomSize(BaseModel):
    width_cm: float
    height_cm: float


class OrderItem(BaseModel):
    product_code: str
    material_code: str | None
    color_name: str | None
    quantity: int = Field(gt=0)
    size_mode: Literal["chart", "custom", "none"]
    size_chart_id: str | None
    sizes: dict[str, int] | None
    custom_spec: CustomSize | None
    notes: str | None
    unit_price_estimate: None


class OrderSubmission(BaseModel):
    order_code: str
    created_at: AwareDatetime = Field(description="Waktu server ketika pembeli mengonfirmasi pesanan, dengan offset WIB.")
    source: Literal["chatbot"]
    status: Literal["draft"]
    customer_name: str
    customer_whatsapp: str = Field(pattern=WHATSAPP_PATTERN, description="Nomor WhatsApp pemesan dalam format +628…")
    deadline: str = Field(pattern=r"^\d{8}$", description="Tanggal target pengambilan dalam format YYYYMMDD.")
    pickup_time: str | None = Field(pattern=r"^\d{2}:\d{2}$", description="Jam pengambilan WIB jika diisi.")
    items: list[OrderItem] = Field(min_length=1)
    total_estimate: None
    order_summary: str


class Handoff(BaseModel):
    reason: str
    label: str
    url: str


class ChatDraft(BaseModel):
    model_config = ConfigDict(extra="allow")

    customer_whatsapp: str | None = Field(pattern=WHATSAPP_PATTERN, description="Nomor WhatsApp yang sudah dikumpulkan, atau null.")


class ChatResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    reply: str
    intent: str
    state: str | None
    confidence: float
    draft: ChatDraft | None
    missing_fields: list[str]
    warnings: list[str]
    ready_to_submit: bool
    order: OrderSubmission | None = Field(default=None, description="Pesanan terkonfirmasi untuk disimpan oleh backend FS.")
    handoff: Handoff | None = None
    handoff_links: dict[str, str] | None = None


def create_order(draft: dict) -> dict:
    now = datetime.now(WIB)
    order_code = f"DRF-{now:%Y%m%d}-{uuid4().hex[:12].upper()}"
    created_line = f"- Dibuat: {engine.format_date(now.strftime('%Y%m%d'))} pukul {now:%H:%M} WIB"
    order_summary = draft["order_summary"].replace("Ringkasan pesanan:\n", f"Ringkasan pesanan:\n{created_line}\n", 1)
    order = OrderSubmission(
        **{**draft, "order_summary": order_summary},
        order_code=order_code, created_at=now.replace(microsecond=0), source="chatbot", status="draft",
    )
    return {"code": order_code, "warning": None, "order": order.model_dump(mode="json")}


@asynccontextmanager
async def lifespan(_app):
    engine._model()
    yield


def require_service_key(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    expected = os.getenv("KONVEKSI99_API_KEY")
    if expected and (not credentials or not compare_digest(credentials.credentials.encode(), expected.encode())):
        raise HTTPException(401, "Kredensial layanan diperlukan.", headers={"WWW-Authenticate": "Bearer"})


app = FastAPI(
    title="Konveksi 99 | Chatbot API",
    version="1.1.0",
    description="Backend FS meneruskan pesan dan menyimpan response.order setelah konfirmasi pembeli.",
    lifespan=lifespan,
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post(
    "/chat", response_model=ChatResponse, response_model_exclude_unset=True,
    dependencies=[Depends(require_service_key)],
    responses={401: {"description": "Token antarserver tidak valid atau belum dikirim."}},
)
def chat(message: ChatMessage, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return engine.handle(message.session_id, message.text, order_saver=create_order)


if __name__ == "__main__":
    parser = ArgumentParser(description="Jalankan API chatbot Konveksi 99.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.host not in {"127.0.0.1", "::1", "localhost"} and not os.getenv("KONVEKSI99_API_KEY"):
        parser.error("Atur KONVEKSI99_API_KEY untuk akses dari perangkat lain.")
    uvicorn.run(app, host=args.host, port=args.port, workers=1)
