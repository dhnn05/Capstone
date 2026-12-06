"""Uji beberapa giliran melalui endpoint FastAPI, termasuk perubahan isi draf."""
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

import engine
from app import app


CASES_FILE = Path(__file__).resolve().parents[1] / "data" / "dialogue_cases.json"


class ReplayDate(date):
    @classmethod
    def today(cls):
        return cls(2026, 11, 26)


class DialogueTests(TestCase):
    def setUp(self):
        resources = ExitStack()
        self.addCleanup(resources.close)
        temp = Path(resources.enter_context(TemporaryDirectory()))
        resources.enter_context(patch.multiple(
            engine, SESSIONS={}, DRAFTS_PATH=temp / "drafts.jsonl",
            UNLABELED_PATH=temp / "unlabeled.csv", DASHBOARD_URL=None, date=ReplayDate,
        ))
        self.client = resources.enter_context(TestClient(app))

    def send(self, sid, text):
        response = self.client.post("/chat", json={"session_id": sid, "text": text})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_dialogue_cases(self):
        cases = json.loads(CASES_FILE.read_text(encoding="utf8"))
        for i, case in enumerate(cases):
            with self.subTest(scenario=case["scenario"]):
                saved_before = len(self.client.get("/drafts").json())
                for step in case["steps"]:
                    with self.subTest(message=step["text"]):
                        result = self.send(str(i), step["text"])
                        for key in ("intent", "state"):
                            if key in step:
                                self.assertEqual(result[key], step[key], result["reply"])
                        if "date_confirmation_pending" in step:
                            self.assertEqual(bool(result.get("date_confirmation_pending")), step["date_confirmation_pending"])
                        for fragment in step.get("reply_has", []):
                            self.assertIn(fragment, result["reply"])
                        for fragment in step.get("reply_lacks", []):
                            self.assertNotIn(fragment, result["reply"])
                        if "draft" in step:
                            draft = result["draft"]
                            fields = {**(draft or {}), **(draft["items"][0] if draft else {})}
                            for key, value in step["draft"].items():
                                self.assertIn(key, fields)
                                self.assertEqual(fields[key], value, result["reply"])
                        if "saved" in step:
                            self.assertEqual(len(self.client.get("/drafts").json()) - saved_before, step["saved"])

    def test_double_confirmation_saves_one_draft(self):
        text = "Nama: Tim Demo\nProduk: Kaos\nBahan: Combed\nUkuran: S 2\nTenggat: 20 Desember 2099"
        self.assertTrue(self.send("same-session", text)["ready_to_submit"])
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.send("same-session", "setuju"), range(2)))
        self.assertEqual(sum("order_code" in result for result in results), 1)
        self.assertEqual(len(self.client.get("/drafts").json()), 1)

    def test_draft_and_topic_are_session_specific(self):
        self.send("satu", "mau pesan kaos")
        self.send("dua", "mau pesan jersey")
        self.assertIn("Cotton", self.send("satu", "bahannya apa?")["reply"])
        self.assertIn("Dryfit", self.send("dua", "bahannya apa?")["reply"])
