import os
import tempfile
import unittest
from datetime import date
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

    def test_relative_correction_across_year(self):
        class December(date):
            @classmethod
            def today(cls):
                return cls(2098, 12, 30)

        with patch("tools.conversation.date", December):
            self.turn("Book a haircut tomorrow at two pm for Priya")
            self.assertTrue(self.draft["pending"])
            reply = self.turn("Actually, make it the day after tomorrow, sometime in the evening")
        self.assertEqual(self.draft["day"], "2099-01-01")
        self.assertIn("6:00 PM", reply)
        self.assertNotIn("2:00 PM", reply)
        self.assertFalse(self.draft["pending"])
        self.turn("confirm booking")
        self.assertEqual(self.appointments(), [])
        self.turn("that one please")
        self.assertTrue(self.draft["pending"])
        self.turn("confirm booking")
        row, = self.appointments()
        self.assertEqual((row["date"], row["time"], row["name"]), ("2099-01-01", "6:00 PM", "Priya"))

    def test_ordinal_only_uses_previously_offered_slots(self):
        self.turn("A haircut Monday morning")
        self.assertEqual(self.draft["offered"], ["10:00 AM", "11:30 AM"])
        self.turn("the second one for Sam")
        self.assertEqual(self.draft["time"], "11:30 AM")
        self.turn("No, make it a facial instead")
        self.assertEqual(self.draft["service"], "facial")
        self.assertEqual(self.draft["name"], "Sam")
        self.assertEqual(self.draft["offered"], ["10:30 AM"])
        self.assertFalse(self.draft["pending"])
        self.turn("the second one")
        self.assertFalse(self.draft["pending"])
        self.assertEqual(self.appointments(), [])

    def test_out_of_slots_does_not_widen_preference(self):
        reply = self.turn("hair color monday evening")
        self.assertIn("no evening", reply.lower())
        self.assertNotIn("2:30 PM", reply)
        self.assertIn("2:30 PM", self.turn("how about the afternoon?"))

    def test_changed_availability_does_not_shift_ordinal(self):
        self.turn("haircut monday morning")
        original = self.draft.copy()
        self.turn("10 am for Sam")
        self.turn("confirm booking")
        self.draft = original
        self.turn("first one for Priya")
        self.assertFalse(self.draft["pending"])
        self.assertEqual(self.draft["time"], "")
        self.assertEqual(len(self.appointments()), 1)

    def test_ambiguous_correction_blocks_stale_confirmation(self):
        self.turn("haircut monday at 2pm for Sam")
        self.turn("actually morning or evening")
        self.turn("confirm booking")
        self.assertEqual(self.appointments(), [])

    def test_chat_then_voice(self):
        data = self.client.post("/chat", json={
            "message": "I'm looking for a haircut Monday at six in the evening for Sam",
            "draft": {},
        }).json()
        self.assertIn("confirm booking", data["reply"])
        self.assertIn("six p.m", data["speech"])
        self.assertEqual(self.appointments(), [])
        self.draft = data["draft"]
        self.turn("actually make it tuesday morning")
        self.turn("first one")
        self.assertEqual(self.draft["time"], "10:00 AM")
        self.turn("confirm booking")
        row, = self.appointments()
        self.assertEqual(row["name"], "Sam")
        self.assertEqual(date.fromisoformat(row["date"]).weekday(), 1)

    def test_unqualified_time_cannot_reuse_previous_time(self):
        self.turn("Book a haircut Monday at 2 pm for Sam")
        self.turn("make it four instead")
        self.turn("confirm booking")
        self.assertEqual(self.appointments(), [])

    def test_invalidated_choice_when_changing_dates(self):
        self.turn("Haircut Monday morning")
        self.turn("actually Tuesday the second one")
        self.assertFalse(self.draft["time"])
        self.assertFalse(self.draft["pending"])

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
