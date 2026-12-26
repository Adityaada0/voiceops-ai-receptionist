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

    def test_spoken_dates(self):
        for iso, expected in [
            ("2026-12-29", "December twenty-ninth, twenty twenty six"),
            ("2028-02-29", "February twenty-ninth, twenty twenty eight"),
            ("2000-01-01", "January first, two thousand"),
            ("2005-05-02", "May second, two thousand five"),
            ("1999-10-03", "October third, nineteen ninety nine"),
            ("2030-09-30", "September thirtieth, twenty thirty"),
            ("2031-03-31", "March thirty-first, twenty thirty one"),
        ]:
            self.assertEqual(spoken(iso), expected)
        unchanged = "2026-02-29, 2026-13-02, APT-2026-12-29, 2026-12-29T03:00"
        self.assertEqual(spoken(unchanged), unchanged)

    def test_dates_and_times_in_one_reply(self):
        text = "Try 2026-12-29 at 10:00 PM or 2027-01-01 at 9:30 AM."
        actual = spoken(text)
        self.assertEqual(actual, "Try December twenty-ninth, twenty twenty six at ten p.m "
                         "or January first, twenty twenty seven at nine thirty a.m.")
        self.assertEqual(spoken(actual), actual)
        with patch("tools.heart.available", return_value=True), patch(
                "tools.heart.synthesize", return_value=b"wav") as synth:
            self.client.post("/tts", json={"text": text})
            synth.assert_called_once_with(actual)

    def test_display_keeps_iso_date(self):
        data = self.client.post("/chat", json={"message": "haircut slots on 2099-12-29"}).json()
        self.assertIn("2099-12-29", data["reply"])
        self.assertIn("December twenty-ninth", data["speech"])
        self.assertNotIn("2099-12-29", data["speech"])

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
