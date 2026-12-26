import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import app
from tools.spoken import spoken


class VoiceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, VOICEOPS_MODE="local", VOICEOPS_DB=folder.name+"/sample.db")
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(app)
        self.draft = {}

    def turn(self, text):
        response = self.client.post("/call/turn", json={"message": text, "draft": self.draft})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.draft = data["draft"]
        return data["reply"]

    def appointments(self):
        return self.client.get("/calendar/appointments").json()

    def test_clock(self):
        self.assertEqual(spoken("10:00 PM, 10:00 AM, 4:30 pm."), "ten p.m, ten a.m, four thirty p.m.")
        self.assertEqual(spoken("12:05am to 01:45 P.M."), "twelve oh five a.m to one forty five p.m.")
        self.assertEqual(spoken("10:00, 13:00 PM, 9:60 PM, APT-0001"), "ten o'clock, 13:00 PM, 9:60 PM, APT-0001")

    def test_display_and_speech(self):
        data = self.client.post("/chat", json={"message": "opening hours"}).json()
        self.assertIn("10:00 AM", data["reply"])
        self.assertIn("ten a.m", data["speech"])
        with patch("tools.heart.available", return_value=True), patch("tools.heart.synthesize", return_value=b"wav") as synth:
            self.client.post("/tts", json={"text": "See you at 10:00 PM"})
            synth.assert_called_once_with("See you at ten p.m")

    def test_service_change_and_confirmation(self):
        self.turn("I'd like a haircut on Monday")
        self.turn("two p m")
        self.turn("actually make it a facial instead")
        self.assertEqual(self.draft["time"], "")
        self.turn("ten thirty a m")
        self.assertIn("Priya", self.turn("my name is Priya"))
        self.assertTrue(self.draft["pending"])
        self.turn("What are the opening hours?")
        self.turn("yes")
        self.assertEqual(self.appointments(), [])
        self.assertIn("APT-0001", self.turn("confirm booking"))
        self.turn("confirm booking")
        row, = self.appointments()
        self.assertEqual((row["service"], row["time"], row["name"]), ("facial", "10:30 AM", "Priya"))

    def test_cancellation(self):
        self.turn("Book a haircut for monday at two pm for Sam")
        self.assertTrue(self.draft["pending"])
        self.turn("cancel")
        self.turn("confirm booking")
        self.assertEqual(self.appointments(), [])

    def test_closed_or_unavailable(self):
        self.assertIn("closed", self.turn("haircut sunday"))
        self.turn("Monday at ten pm for Sam")
        self.turn("confirm booking")
        self.assertEqual(self.appointments(), [])

    def test_race_after_readback(self):
        self.turn("book haircut monday at 2pm for Priya")
        other = self.draft.copy()
        self.turn("confirm booking")
        self.draft = dict(other, name="Sam")
        self.assertIn("Not booked", self.turn("confirm booking"))
        self.assertEqual(len(self.appointments()), 1)
