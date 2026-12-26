"""Run eight repeatable local scenarios against an isolated calendar."""
import os
from datetime import date, timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch


def run_eval():
    with TemporaryDirectory() as folder, patch.dict(
        os.environ, VOICEOPS_MODE="local", VOICEOPS_DB=folder + "/calendar.db"
    ):
        from agent import run_agent
        from tools.calendar_tool import get_booked_appointments
        day = (date.today() + timedelta(days=8 - date.today().weekday())).isoformat()
        cases = [
            ("What are your timings?", "answer_faq", "10:00 AM"),
            ("Price for haircut?", "answer_faq", "500"),
            (f"Book a haircut on {day} at 2pm, my name is Priya", "book_appointment", "Priya"),
            ("Hi", None, "Hello"),
            ("Where are you located?", "answer_faq", "Indiranagar"),
            (f"Book facial on {day} at 10:30am for Rahul", "book_appointment", "Rahul"),
            ("Do you have home service?", "answer_faq", "only in-salon"),
            (f"Book spa on {day} at 3pm, name is Ananya", "book_appointment", "Ananya"),
        ]
        failures = []
        for message, tool, expected in cases:
            result = run_agent(message)
            actual = [t["tool"] for t in result["tool_results"]]
            ok = actual == ([tool] if tool else []) and expected in result["reply"]
            print("PASS" if ok else "FAIL", message, "->", result["reply"])
            if not ok:
                failures.append(message)
        booked = [(b["name"], b["service"], b["time"], b["date"]) for b in get_booked_appointments()]
        if booked != [("Priya", "haircut", "2:00 PM", day), ("Rahul", "facial", "10:30 AM", day),
                      ("Ananya", "spa", "3:00 PM", day)]:
            failures.append("stored bookings")
        if failures:
            raise SystemExit("Failed: " + ", ".join(failures))
        print("8/8 scenarios passed. Verified all three stored appointments.")


if __name__ == "__main__":
    run_eval()
