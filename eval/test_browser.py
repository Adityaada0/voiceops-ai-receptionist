"""Local API contract tests. No microphone, paid account or network required."""
import os
import socket
from datetime import date, timedelta
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import app


class BrowserTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, VOICEOPS_DB=folder.name + "/calendar.sqlite3",
                         VOICEOPS_MODE="local", GROQ_API_KEY="gsk_test", OPENAI_API_KEY="sk-test")
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(app)
        self.day = (date.today() + timedelta(days=8 - date.today().weekday())).isoformat()

    def chat(self, msg, history=None):
        response = self.client.post("/chat", json={"message": msg, "history": history or []})
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_offline(self):
        original = socket.socket.connect
        external = []

        def local_only(sock, address):
            # Windows asyncio builds its internal socket pair over loopback.
            if address[0] not in ("127.0.0.1", "::1"):
                external.append(address)
                raise AssertionError("network access")
            return original(sock, address)

        with patch("socket.socket.connect", local_only):
            self.assertIn("Talk to Ava", self.client.get("/").text)
            self.assertFalse(self.client.get("/health").json()["cloud_voice"])
            with patch("tools.heart.available", return_value=False):
                self.assertEqual(self.client.post("/tts", json={"text": "test"}).status_code, 503)
            self.assertEqual(self.chat("Hi")["mode"], "local")
            self.assertIn("UPI", self.chat("How do I pay?")["reply"])
            self.assertIn("30-45", self.chat("How long does a haircut take?")["reply"])

        self.assertFalse(external)

    def test_local_heart_with_provider_keys_present(self):
        with patch("tools.heart.available", return_value=True), patch(
            "tools.heart.synthesize", return_value=b"local audio"
        ) as synth:
            self.assertTrue(self.client.get("/health").json()["heart"])
            self.assertEqual(self.client.post("/tts", json={"text": " "}).status_code, 400)
            response = self.client.post("/tts", json={"text": " Hi! "})
            synth.assert_called_once_with("Hi!")
            self.assertEqual(response.headers["X-TTS"], "af_heart")
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(response.content, b"local audio")
            synth.side_effect = RuntimeError("Model failed")
            with self.assertLogs(level="ERROR"):
                self.assertEqual(self.client.post("/tts", json={"text": "Hi"}).status_code, 503)

    def test_followup_and_duplicate(self):
        question = f"Haircut slots on {self.day}"
        first = self.chat(question)
        history = [{"role": "user", "content": question}, {"role": "assistant", "content": first["reply"]}]
        reply = self.chat("two p m for Priya", history)
        self.assertIn("APT-0001", reply["reply"])
        duplicate = self.chat(f"Book a haircut on {self.day} at 02:00 PM for Jay")
        self.assertIn("Not booked", duplicate["reply"])
        self.assertNotIn("2:00 PM", self.chat(question)["reply"])
        rows = self.client.get("/calendar/appointments").json()
        self.assertEqual([r["name"] for r in rows], ["Priya"])

    def test_callback_only_on_request(self):
        with patch("tools.crm_tool.LEADS", []):
            self.chat("Hi")
            self.chat("Call me back")
            self.assertFalse(self.client.get("/crm/leads").json())
            self.chat("Call me back at 5550101010, my name is Sam")
            lead, = self.client.get("/crm/leads").json()
            self.assertEqual(lead["name"], "Sam")

    def test_recording_contract(self):
        with patch("tools.speech.available", return_value=False):
            self.assertEqual(self.client.post("/transcribe").status_code, 503)
        with patch("tools.speech.available", return_value=True):
            headers = {"Content-Type": "application/octet-stream"}
            for body, status in [(b"x", 400), (b"x"*520000, 413)]:
                self.assertEqual(self.client.post("/transcribe", headers=headers, content=body).status_code, status)
            with patch("tools.speech.transcribe", return_value="book a haircut") as decode:
                res = self.client.post("/transcribe", headers=headers, content=b"12")
                self.assertEqual(res.json()["text"], "book a haircut")
                decode.assert_called_once_with(b"12")
                self.assertEqual(self.client.get("/calendar/appointments").json(), [])
