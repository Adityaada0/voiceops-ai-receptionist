import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from unittest.mock import patch

from agent import run_agent
from tools.calendar_tool import book_appointment, check_availability, get_booked_appointments


class LocalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, VOICEOPS_DB=tmp.name + "/test.db", VOICEOPS_MODE="local")
        env.start()
        self.addCleanup(env.stop)
        self.day = (date.today() + timedelta(days=8 - date.today().weekday())).isoformat()

    def test_name_and_minutes(self):
        result = run_agent(f"Book a facial on {self.day} at 10:30 am for Rahul")
        booking, = get_booked_appointments()
        self.assertEqual((booking["name"], booking["time"], booking["date"]),
                         ("Rahul", "10:30 AM", self.day))
        self.assertIn(booking["id"], result["reply"])

    def test_tomorrow(self):
        result = run_agent("Any haircut slots tomorrow?")
        self.assertEqual(result["tool_results"][0]["args"]["date"],
                         (date.today() + timedelta(days=1)).isoformat())

    def test_concurrent_booking(self):
        def reserve(i):
            return book_appointment(str(i), self.day, "2:00 PM", "haircut")["success"]
        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(sum(pool.map(reserve, range(12))), 1)
        self.assertNotIn("2:00 PM", check_availability(self.day)["available_slots"])
        self.assertEqual(len(get_booked_appointments()), 1)

    def test_faq(self):
        self.assertIn("2 hours", run_agent("What is the cancellation policy?")["reply"])
        self.assertIn("2000", run_agent("Hair colour price")["reply"])

    def test_rejections(self):
        for day, hour in [("2000-01-01", "2pm"), ("bad", "2pm"),
                          (self.day, "8:00 PM"), (self.day, "13:00 PM"),
                          ((date.fromisoformat(self.day) + timedelta(days=5)).isoformat(), "2pm")]:
            self.assertFalse(book_appointment("R", day, hour, "haircut")["success"])
        self.assertEqual(get_booked_appointments(), [])

    def test_no_accidental_bookings(self):
        for msg in ["Book a haircut at 2pm for Sam", "Book a haircut tomorrow at 2",
                    f"Any haircut slots on {self.day} at 2pm?",
                    f"Don't book a haircut on {self.day} at 2pm for Sam",
                    f"Cancel my booking on {self.day} at 2pm"]:
            run_agent(msg)
        self.assertEqual(get_booked_appointments(), [])
