"""Demo lokal FastAPI untuk dashboard pembeli dan admin Konveksi 99."""
from argparse import ArgumentParser
from contextlib import asynccontextmanager
from hmac import compare_digest
import os
from pathlib import Path
import secrets
import sqlite3
from threading import Lock
from time import monotonic

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import uvicorn

import engine
import knowledge
from orders import Orders, STATUS_LABELS


BASE = Path(__file__).resolve().parent
ADMIN_COOKIE = "konveksi99_admin"
LOGIN_SECONDS = 8 * 60 * 60
CATALOG = {
    product["code"]: {
        "name": product["name"],
        "materials": {material["code"]: material["name"] for material in product["materials"]},
    }
    for product in knowledge.PRODUCTS
}


class Message(BaseModel):
    session_id: str = Field(min_length=1, max_length=150)
    text: str = Field(min_length=1, max_length=2500)


class Login(BaseModel):
    password: str = Field(min_length=1, max_length=512)


class StatusUpdate(BaseModel):
    status: str
    expected_status: str


def create_app(db_path: Path, admin_password: str | None = None) -> FastAPI:
    orders = Orders(db_path)
    password = admin_password or secrets.token_urlsafe(18)
    admin_sessions: dict[str, float] = {}
    session_lock = Lock()

    @asynccontextmanager
    async def lifespan(_app):
        original_log = engine.UNLABELED_PATH
        engine.UNLABELED_PATH = None
        try:
            orders.initialize()
            print("Menyiapkan model chatbot…", flush=True)
            if not admin_password:
                print(f"Kata sandi admin demo: {password}", flush=True)
            engine._model()
            yield
        finally:
            engine.UNLABELED_PATH = original_log

    app = FastAPI(title="Konveksi 99 | Pembeli dan Admin", lifespan=lifespan)
    app.mount("/assets", StaticFiles(directory=BASE / "assets"), name="assets")
    private = {"Cache-Control": "no-store"}

    def admin_required(request: Request) -> str:
        token = request.cookies.get(ADMIN_COOKIE, "")
        with session_lock:
            if admin_sessions.get(token, 0) <= monotonic():
                admin_sessions.pop(token, None)
                raise HTTPException(401, "Masuk sebagai admin untuk mengakses pesanan.")
        return token

    @app.get("/", include_in_schema=False)
    def buyer_page():
        return FileResponse(BASE / "pembeli.html", headers=private)

    @app.get("/admin", include_in_schema=False)
    def admin_page():
        return FileResponse(BASE / "admin.html", headers=private)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/catalog")
    def catalog():
        return {"products": CATALOG, "statuses": STATUS_LABELS, "whatsapp": engine.ADMIN_WHATSAPP}

    @app.post("/chat")
    def chat(message: Message, response: Response):
        response.headers.update(private)
        try:
            return engine.handle(message.session_id, message.text, order_saver=orders.save)
        except sqlite3.Error as error:
            raise HTTPException(503, "Pesanan belum dapat disimpan. Coba tekan Setuju lagi.") from error

    @app.get("/api/buyer/orders/{code}")
    def order_status(code: str, response: Response, x_order_token: str = Header(default="")):
        order = orders.status(code, x_order_token)
        if not order:
            raise HTTPException(404, "Pesanan tidak ditemukan.")
        response.headers.update(private)
        return order

    @app.post("/api/admin/session")
    def login(credentials: Login, request: Request, response: Response):
        if not compare_digest(credentials.password.encode("utf-8"), password.encode("utf-8")):
            raise HTTPException(401, "Kata sandi admin salah.")
        token = secrets.token_urlsafe(32)
        now = monotonic()
        with session_lock:
            for expired in [key for key, expiry in admin_sessions.items() if expiry <= now]:
                del admin_sessions[expired]
            admin_sessions.pop(request.cookies.get(ADMIN_COOKIE, ""), None)
            admin_sessions[token] = now + LOGIN_SECONDS
        response.headers.update(private)
        response.set_cookie(
            ADMIN_COOKIE, token, max_age=LOGIN_SECONDS, httponly=True,
            secure=request.url.scheme == "https", samesite="strict", path="/api/admin",
        )
        return {"ok": True}

    @app.delete("/api/admin/session")
    def logout(response: Response, token: str = Depends(admin_required)):
        with session_lock:
            admin_sessions.pop(token, None)
        response.headers.update(private)
        response.delete_cookie(ADMIN_COOKIE, path="/api/admin")
        return {"ok": True}

    @app.get("/api/admin/orders", dependencies=[Depends(admin_required)])
    def list_orders(response: Response):
        response.headers.update(private)
        return orders.list()

    @app.patch("/api/admin/orders/{code}", dependencies=[Depends(admin_required)])
    def update_order(code: str, update: StatusUpdate, response: Response):
        if update.status not in STATUS_LABELS or update.expected_status not in STATUS_LABELS:
            raise HTTPException(422, "Status pesanan tidak dikenal.")
        result = orders.update_status(code, update.status, update.expected_status)
        if result == "missing":
            raise HTTPException(404, "Pesanan tidak ditemukan.")
        if result == "conflict":
            raise HTTPException(409, "Status sudah diubah di sesi admin lain. Periksa status terbaru lalu coba lagi.")
        response.headers.update(private)
        return {"order_code": code, "status": update.status}

    return app


app = create_app(
    Path(os.getenv("KONVEKSI99_DB", str(BASE / "data" / "orders.sqlite3"))),
    os.getenv("KONVEKSI99_ADMIN_PASSWORD"),
)


if __name__ == "__main__":
    parser = ArgumentParser(description="Jalankan dashboard Konveksi 99.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.host == "127.0.0.1":
        print(f"Pembeli: http://127.0.0.1:{args.port}/", flush=True)
        print(f"Admin:   http://127.0.0.1:{args.port}/admin", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, workers=1)
