"""Penyimpanan draf yang dibaca oleh dashboard pembeli dan admin."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import secrets
import sqlite3
from uuid import uuid4


WIB = timezone(timedelta(hours=7), name="WIB")
STATUS_LABELS = {
    "draft": "Menunggu admin",
    "konsultasi": "Konsultasi",
    "menunggu_dp": "Menunggu DP",
    "desain": "Desain",
    "validasi_desain": "Persetujuan desain",
    "produksi": "Produksi",
    "menunggu_pelunasan": "Menunggu pelunasan",
    "siap_diambil": "Siap diambil",
    "selesai": "Selesai",
    "dibatalkan": "Dibatalkan",
}


class Orders:
    def __init__(self, path: Path):
        self.path = path

    def connect(self):
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return closing(connection)

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY,
                    order_code TEXT NOT NULL UNIQUE,
                    tracking_token TEXT NOT NULL,
                    draft TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'draft',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

    def save(self, draft: dict) -> dict:
        now = datetime.now(WIB)
        stamp = now.isoformat(timespec="seconds")
        code = f"DRF-{now:%Y%m%d}-{uuid4().hex[:12].upper()}"
        token = secrets.token_urlsafe(32)
        with self.connect() as connection, connection:
            connection.execute(
                """INSERT INTO orders (order_code, tracking_token, draft, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (code, token, json.dumps(draft, ensure_ascii=False), stamp, stamp),
            )
        return {"code": code, "tracking_token": token, "warning": None}

    def list(self) -> list[dict]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT order_code, draft, status, created_at, updated_at FROM orders ORDER BY id DESC"
            ).fetchall()
        return [{**json.loads(row["draft"]), **{key: row[key] for key in row.keys() if key != "draft"}} for row in rows]

    def status(self, code: str, token: str) -> dict | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT order_code, status, updated_at FROM orders WHERE order_code = ? AND tracking_token = ?",
                (code, token),
            ).fetchone()
        return dict(row) if row else None

    def update_status(self, code: str, status: str, expected_status: str) -> str:
        with self.connect() as connection, connection:
            result = connection.execute(
                "UPDATE orders SET status = ?, updated_at = ? WHERE order_code = ? AND status = ?",
                (status, datetime.now(WIB).isoformat(timespec="seconds"), code, expected_status),
            )
            if result.rowcount:
                return "updated"
            exists = connection.execute("SELECT 1 FROM orders WHERE order_code = ?", (code,)).fetchone()
            return "conflict" if exists else "missing"
