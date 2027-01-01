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

    def test_menu_and_range_clarification(self):
        for endpoint in ("/chat", "/call/turn"):
            draft = {}
            def ask(message):
                nonlocal draft
                result = self.client.post(endpoint, json={"message": message, "draft": draft,
                                                          "language": "auto"}).json()
                draft = result["draft"]
                return result
            menu = ask("what kinda service do u provide")
            for service in ("Haircut", "Hair Color", "Facial", "Manicure", "Hair Spa",
                            "Bridal Package", "Beard Trim"):
                self.assertIn(service, menu["reply"])
            self.assertNotIn("/", menu["speech"])
            self.assertIn("500 rupees for men and 800 rupees for women", menu["speech"])
            detail = ask("which one 1000 to 3500 or 1000 and 3500 rs")
            self.assertIn("1000 rupees to 3500 rupees", detail["speech"])
            self.assertIn("range", detail["reply"])
            repair = ask("what are u saying , when i asked about it")
            self.assertIn("lowest", repair["reply"])
            self.assertIn("facial", repair["reply"])
            self.assertIn("UPI", ask("do you take cards")["reply"])
            self.assertFalse(draft["service"])
        self.assertFalse(self.appointments())

    def test_price_questions_leave_booking_intact(self):
        self.turn("haircut monday at 2 pm for Aman")
        self.assertTrue(self.draft["pending"])
        self.assertIn("for men", self.turn("how much is it"))
        self.assertIn("separate prices", self.turn("is that a range"))
        self.assertTrue(self.draft["pending"])
        self.assertEqual(self.draft["time"], "2:00 PM")
        self.assertFalse(self.appointments())

    def test_spoken_menu_punctuation(self):
        self.assertEqual(spoken("Rs. 1,000 - Rs. 3,500"), "1000 rupees to 3500 rupees")
        self.assertEqual(spoken("Men/Women"), "Men and Women")
        self.assertEqual(spoken("Haircut (Men/Women): Rs. 500 / Rs. 800"),
                         "Haircuts cost 500 rupees for men and 800 rupees for women")

    def test_model_relative_search_requires_new_selection(self):
        for label, request, expected in [
            ("later", "something a little later", ["4:30 PM", "6:00 PM"]),
            ("earlier", "could I come earlier", ["10:00 AM", "11:30 AM"]),
        ]:
            self.draft = {}
            self.turn("haircut Monday at 2 pm for Aman")
            with patch("tools.understanding._label", return_value=label):
                self.turn(request)
            self.assertEqual(self.draft["offered"], expected)
            self.assertFalse(self.draft["pending"])
            self.assertFalse(self.draft["time"])
            self.assertEqual(self.draft["name"], "Aman")
            self.turn("confirm booking")
            self.assertFalse(self.appointments())

    def test_schedule_suggestions_use_calendar(self):
        self.turn("haircut")
        with patch("tools.understanding._label", return_value="soonest"):
            self.turn("how soon could you fit me in")
        self.assertEqual(len(self.draft["offered"]), 1)
        self.assertFalse(self.draft["time"])
        self.turn("monday")
        with patch("tools.understanding._label", return_value="evening"):
            self.turn("office se nikalne ke baad")
        self.assertEqual(self.draft["offered"], ["6:00 PM"])
        with patch("tools.understanding._label", return_value="repeat"):
            self.assertIn("6:00 PM", self.turn("what were my options again"))
        self.assertFalse(self.draft["pending"])

    def test_explicit_preferences_skip_classifier(self):
        with patch("tools.understanding._load") as load:
            self.turn("haircut Monday")
            self.turn("lunch ke baad koi slot hai")
            self.assertEqual(self.draft["offered"], ["2:00 PM", "4:30 PM"])
            self.turn("2 pm")
            self.turn("thoda pehle ho sakta hai")
            self.assertEqual(self.draft["offered"], ["10:00 AM", "11:30 AM"])
            self.turn("2 pm for Aman")
            self.turn("yeah go ahead")
            self.assertFalse(self.appointments())
            self.turn("confirm booking")
            self.assertEqual(len(self.appointments()), 1)
            load.assert_not_called()

    def test_mid_booking_faq_preserves_choices_and_pending_slot(self):
        self.turn("haircut Monday")
        with patch("tools.understanding._label") as infer:
            for question, fact in [
                ("Can I park my car there?", "basement"),
                ("gaadi park kar sakta hu?", "basement"),
                ("Where can I park?", "basement"),
                ("Do you take cards?", "UPI"),
                ("card chalega?", "UPI"),
            ]:
                before = self.draft
                self.assertIn(fact, self.turn(question))
                self.assertEqual(before, self.draft)
            self.turn("second")
            self.turn("Park")
            self.assertEqual(self.draft["name"], "Park")
            self.assertTrue(self.draft["pending"])
            before = self.draft
            self.assertIn("UPI", self.turn("Can I pay by card?"))
            self.assertEqual(before, self.draft)
            self.assertEqual(self.appointments(), [])
            infer.assert_not_called()
        self.turn("confirm booking")
        self.assertEqual([a["time"] for a in self.appointments()], ["11:30 AM"])

    def test_relative_feedback_replaces_pending_time(self):
        for feedback, slots in [
            ("That's too early for me", ["4:30 PM", "6:00 PM"]),
            ("bahut jaldi hai", ["4:30 PM", "6:00 PM"]),
            ("That is too late", ["10:00 AM", "11:30 AM"]),
            ("bahut late hai", ["10:00 AM", "11:30 AM"]),
        ]:
            with self.subTest(feedback=feedback):
                self.draft = {}
                self.turn("haircut Monday at 2 pm for Aman")
                with patch("tools.understanding._label") as infer:
                    self.turn(feedback)
                    infer.assert_not_called()
                self.assertEqual(self.draft["offered"], slots)
                self.assertEqual(self.draft["name"], "Aman")
                self.assertFalse(self.draft["pending"])
                self.turn("confirm booking")
                self.assertEqual(self.appointments(), [])

    def test_pause_faq_resume_then_confirm(self):
        for hesitation in ("Hang on, I need to check with someone first",
                           "Ruko, pehle ghar pe poochna hai", "not yet"):
            with self.subTest(hesitation=hesitation):
                self.draft = {}
                self.turn("haircut Monday at 2 pm for Aman")
                self.assertIn("resume", self.turn(hesitation))
                self.assertFalse(self.draft["pending"])
                self.assertEqual(self.draft["time"], "2:00 PM")
                self.assertIn("basement", self.turn("Is there somewhere to leave my bike?"))
                self.turn("confirm booking")
                self.assertEqual(self.appointments(), [])
                self.assertIn("Aman", self.turn("resume"))
                self.assertTrue(self.draft["pending"])
                self.assertEqual(self.appointments(), [])
        self.turn("confirm booking")
        self.assertEqual(len(self.appointments()), 1)

    def test_resume_rechecks_slot_and_cancel_clears_pause(self):
        self.turn("haircut Monday at 2 pm for Aman")
        self.turn("give me a minute")
        paused = self.draft
        self.draft = {}
        self.turn("haircut Monday at 2 pm for Priya")
        self.turn("confirm booking")
        self.draft = paused
        self.assertIn("isn't available", self.turn("continue"))
        self.assertFalse(self.draft["pending"])
        self.turn("wait")
        self.turn("cancel")
        self.turn("resume")
        self.assertFalse(self.draft["service"])
        self.assertEqual([a["name"] for a in self.appointments()], ["Priya"])

    def test_relative_time_needs_context(self):
        for phrase in ("Could I come a little sooner?", "Isse thoda aur pehle aa sakta hu?"):
            self.draft = {}
            self.turn("haircut Monday at 2 pm for Riya")
            self.turn(phrase)
            self.assertEqual(self.draft["offered"], ["10:00 AM", "11:30 AM"])
            self.assertFalse(self.draft["pending"])
            self.assertEqual(self.draft["name"], "Riya")
        self.draft = {}
        self.turn("haircut")
        self.turn("jaldi se jaldi kuch milega?")
        self.assertEqual(len(self.draft["offered"]), 1)
        self.assertFalse(self.draft["time"])

    def test_context_classifier_only_suggests_grounded_actions(self):
        self.turn("haircut Monday at 2 pm for Aman")
        with patch("tools.understanding._label", return_value="pause") as model:
            self.turn("I need to run this by my partner")
            self.assertTrue(self.draft["paused"])
            self.assertIn("selected", model.call_args.args[1])
            self.assertNotIn("Aman", model.call_args.args[1])
        self.turn("resume")
        with patch("tools.understanding._label", return_value="payment"):
            self.assertIn("UPI", self.turn("How can I settle the bill?"))
        with patch("tools.understanding._label", return_value="confirm booking"):
            self.turn("I could use some extra time to get there")
            self.assertFalse(self.draft["pending"])
            self.turn("confirm booking")
        self.assertEqual(self.appointments(), [])

    def test_paused_chat_never_confirms_before_resuming(self):
        self.turn("haircut Monday at 2 pm for Aman")
        self.turn("not yet")
        for text in ("yes", "confirm booking", "4:30 pm", "card chalega?"):
            response = self.client.post("/chat", json={"message": text, "draft": self.draft})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["draft"], self.draft)
        self.assertFalse(self.appointments())
        self.turn("aage badho")
        self.assertTrue(self.draft["pending"])
        self.assertFalse(self.appointments())

    def test_mixed_microphone_opt_in(self):
        with patch("tools.speech.available", return_value=True), patch(
                "tools.speech.transcribe", return_value="kal subah") as transcribe:
            response = self.client.post("/transcribe?mixed=true", content=b"12",
                                        headers={"content-type": "application/octet-stream"})
            self.assertEqual(response.json(), {"text": "kal subah"})
            transcribe.assert_called_once_with(b"12", True)

    def test_informal_haircut_conversation(self):
        self.turn("hi")
        self.turn("hmm, im looking for hair cut")
        for question in ("whats the nearest slot u have", "whats the nearest closes date u can give"):
            self.assertIn("next haircut", self.turn(question))
            self.assertEqual(len(self.draft["offered"]), 1)
            self.assertFalse(self.draft["time"])
        self.turn("ok i want haircut on monday")
        self.turn("hmm any thing between 11 to 2 pm")
        self.assertEqual(self.draft["offered"], ["11:30 AM", "2:00 PM"])
        self.assertFalse(self.draft["time"])
        self.assertIn("first name", self.turn("11:30"))
        self.assertIn("Aman", self.turn("Aman"))
        self.assertIn("Did you mean", self.turn("conform"))
        self.assertFalse(self.appointments())
        self.turn("confirm booking")
        self.assertIn("welcome", self.turn("and everthing is good"))
        row, = self.appointments()
        self.assertEqual((row["time"], row["name"]), ("11:30 AM", "Aman"))

    def test_name_before_selection_keeps_both_options(self):
        self.turn("haircut Monday between 11 and 2 pm")
        self.turn("Aman")
        self.assertEqual(self.draft["offered"], ["11:30 AM", "2:00 PM"])
        self.assertFalse(self.draft["pending"])
        self.assertIn("Aman", self.turn("do baje"))
        self.assertEqual(self.draft["time"], "2:00 PM")

    def test_switch_languages(self):
        self.turn("mujhe hair cut chahiye")
        self.assertIn("next haircut", self.turn("sabse jaldi slot kab milega"))
        self.turn("how about monday")
        self.turn("gyarah se do baje ke beech")
        self.assertEqual(self.draft["offered"], ["11:30 AM", "2:00 PM"])
        self.turn("pehla wala")
        self.turn("mera naam Aman hai")
        self.assertTrue(self.draft["pending"])
        self.turn("haan confirm kar do")
        self.assertEqual(self.appointments()[0]["name"], "Aman")

    def test_hindi_transcript(self):
        self.turn("मुझे सोमवार सुबह हेयरकट चाहिए।")
        self.assertEqual(self.draft["offered"], ["10:00 AM", "11:30 AM"])
        self.turn("साढ़े ग्यारह बजे")
        self.turn("Aman")
        self.assertTrue(self.draft["pending"])
        self.turn("नहीं")
        self.assertFalse(self.appointments())

    def test_nearest_skips_unavailable_days(self):
        with patch("tools.conversation.check_availability") as calendar:
            calendar.side_effect = [{"available_slots": slots} for slots in
                                    ([], ["6:00 PM"], ["11:30 AM", "2:00 PM"])]
            self.turn("next available haircut between eleven and two pm")
            self.assertEqual(calendar.call_count, 3)
            self.assertEqual(self.draft["offered"], ["11:30 AM"])

    def test_range_replaces_pending_time(self):
        self.turn("haircut monday at 2pm for Sam")
        self.assertIn("No openings", self.turn("between 12 pm and 1 pm"))
        self.turn("confirm booking")
        self.assertFalse(self.appointments())
        self.assertIn("10:00 AM", self.turn("any time"))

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

    def test_replace_rejected_time(self):
        for request in ("Not 2, make it 4:30 PM", "do nahi, 4:30 pm kar do",
                        "not two pm make it four thirty pm"):
            with self.subTest(request=request):
                self.draft = {}
                self.turn("haircut Monday at 2 pm for Aman")
                day = self.draft["day"]
                self.turn(request)
                self.assertTrue(self.draft["pending"])
                self.assertEqual(self.draft["time"], "4:30 PM")
                self.assertEqual(self.draft["name"], "Aman")
                self.assertEqual(self.draft["day"], day)
                self.assertEqual(self.draft["service"], "haircut")
                self.assertEqual(self.appointments(), [])
        self.turn("confirm booking")
        self.assertEqual([a["time"] for a in self.appointments()], ["4:30 PM"])

    def test_replacement_checks_availability(self):
        self.turn("haircut Monday at 2 pm for Aman")
        self.turn("not 2, make it 9 pm")
        self.assertIn("4:30 PM", self.draft["offered"])
        self.assertFalse(self.draft["time"])
        self.turn("confirm booking")
        self.assertEqual(self.appointments(), [])

    def test_unclear_or_cancelled_correction_cannot_book(self):
        for request in ("nahi", "do cancel, 4:30 pm kar do", "not 2, make it 4",
                        "not 2, make it 4:30 pm or 6 pm", "not 2, make it 4:30 pm, cancel"):
            with self.subTest(request=request):
                self.draft = {}
                self.turn("haircut Monday at 2 pm for Aman")
                self.turn(request)
                self.assertFalse(self.draft["pending"])
                self.turn("confirm booking")
                self.assertEqual(self.appointments(), [])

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
