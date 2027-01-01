import unittest
from unittest.mock import patch

from eval import test_conversation
from tools import advice
from tools.spoken import spoken


class AdviceTests(unittest.TestCase):
    setUp = test_conversation.VoiceTests.setUp
    turn = test_conversation.VoiceTests.turn
    appointments = test_conversation.VoiceTests.appointments

    def test_hair_budget_and_conditional_booking(self):
        self.turn("what kinda service do u provide")
        reply = self.turn("i have fussy hair and dandruff what u recommend")
        self.assertIn("hair spa", reply)
        self.assertIn("dandruff", reply)
        reply = self.turn("ok so which can be under 1000 rs")
        self.assertIn("500", reply)
        self.assertIn("800", reply)
        self.assertNotIn("Beard", reply)
        self.assertIn("cleaning", self.turn("do u guys keep hygine"))
        reply = self.turn("ok i wnat to book apointment but only if they will keep place clean, i can pay extra")
        self.assertIn("hold off", reply)
        self.assertIn("can't agree", self.turn("i will pay but do u agree on my request"))
        self.assertIn("Card is accepted", self.turn("card"))
        self.assertIn("cleaning", self.turn("ok by card"))
        self.assertIn("tools", self.turn("so"))
        self.assertTrue(self.draft["hygiene_required"])
        self.assertFalse(self.appointments())

    def test_hygiene_condition_blocks_stale_confirmations(self):
        self.turn("haircut Monday at 2 pm for Aman")
        self.assertTrue(self.draft["pending"])
        self.turn("Only if you disinfect the tools")
        for msg in ("confirm booking", "yes", "do you take cards?", "confirm booking"):
            self.turn(msg)
            self.assertFalse(self.draft["pending"])
        self.turn("the salon confirmed it")
        self.assertFalse(self.draft["hygiene_required"])
        self.turn("confirm booking")
        self.assertFalse(self.appointments())

    def test_both_haircut_prices_share_one_calendar(self):
        self.turn("frizzy hair and dandruff")
        self.turn("under 1000")
        self.assertIn("day", self.turn("yes"))
        self.assertEqual(self.draft["service"], "haircut")
        self.assertFalse(self.appointments())

    def test_hair_budget_reads_menu_and_clears(self):
        with patch("tools.rag_tool.KB_TEXT", "## Services & Prices\n- Hair Spa: Rs. 825\n- Beard Trim: Rs. 200\n"):
            self.assertIn("825", self.turn("frizzy hair"))
            self.assertIn("825", self.turn("900"))
            self.assertNotIn("200", self.turn("under 500"))
        self.turn("cancel")
        self.assertFalse(self.draft["hair_advice"])

    def test_wedding_budget_to_booking(self):
        self.assertIn("Congratulations", self.turn("Actually, I'm getting married next week"))
        self.assertFalse(self.draft["name"])
        self.assertIn("wedding", self.turn("Budget thoda kam hai").lower())
        self.assertIn("UPI", self.turn("Do you take cards?"))
        reply = self.turn("Rs. 800")
        self.assertIn("500", reply)
        self.assertIn("800", reply)
        self.assertIn("300", reply)
        self.assertNotIn("Facial", reply)
        self.assertFalse(self.draft["service"])
        self.turn("confirm booking")
        self.assertFalse(self.appointments())
        self.turn("haircut monday at 2 pm for Priya")
        self.assertTrue(self.draft["pending"])
        self.assertFalse(self.appointments())
        self.turn("confirm booking")
        self.assertEqual([x["name"] for x in self.appointments()], ["Priya"])

    def test_guest_and_uncertain_amounts(self):
        self.assertNotIn("Congratulations", self.turn("I'm going to a friend's wedding"))
        self.turn("something affordable")
        for amount in ("500 to 800", "1.5k", "700 or 900"):
            self.assertNotIn("Rs.", self.turn(amount))
        self.assertIn("300", self.turn("400 rupees"))
        self.assertNotIn("500", self.turn("under 500"))
        self.assertNotIn("300", self.turn("budget 200"))

    def test_budget_uses_current_menu_and_keeps_price_qualifiers(self):
        menu = ("## Services & Prices\n- Facial: Rs. 900 - Rs. 2200\n"
                "- Hair Color: Rs. 950 onwards\n- Beard Trim: Rs. 425\n## Offers")
        with patch("tools.rag_tool.KB_TEXT", menu):
            reply = self.turn("My budget is 1000")
            self.assertIn("425", reply)
            self.assertNotIn("300", reply)
            self.assertNotIn("950", reply)
            self.assertNotIn("900", reply)

    def test_budget_discussion_never_leaves_stale_confirmation(self):
        self.turn("haircut Monday at 2 pm for Aman")
        self.turn("Can you suggest something cheaper?")
        self.turn("400")
        self.turn("confirm booking")
        self.assertFalse(self.appointments())
        self.assertEqual(self.draft["name"], "Aman")
        self.assertFalse(self.draft["time"])

    def test_amount_is_not_a_time_or_phone(self):
        for msg in ("Monday at 2 pm", "2027-01-04", "9999999999"):
            self.draft = {}
            self.turn("My budget is tight")
            self.assertNotIn("Rs.", self.turn(msg))

    def test_service_choice_then_slot_choice(self):
        self.turn("meri shaadi hai")
        self.turn("budget 800")
        self.turn("payment options?")
        self.turn("second one")
        self.assertEqual(self.draft["service"], "haircut")
        self.assertFalse(self.draft["menu"])
        self.turn("Monday")
        self.turn("second one")
        self.assertEqual(self.draft["time"], "11:30 AM")
        self.assertFalse(self.appointments())

    def test_unavailable_menu_choice_cannot_select_a_slot(self):
        self.turn("under 500")
        self.assertIn("Which service", self.turn("second one"))
        self.assertFalse(self.draft["service"])
        self.turn("that one")
        self.assertEqual(self.draft["service"], "beard")
        self.assertFalse(self.draft["time"])

    def test_invalid_or_broken_model_falls_back(self):
        with patch.dict("sys.modules", llama_cpp=unittest.mock.MagicMock()), \
                patch("tools.understanding.available", return_value=True), \
                patch("tools.understanding._load") as load:
            infer = load.return_value.create_completion
            infer.return_value = {"choices": [{"text": "Booked at 4 PM for Rs. 1"}]}
            self.assertEqual(advice.question("budget", "test"), "What budget works for you?")
            infer.side_effect = RuntimeError("model unavailable")
            with self.assertLogs(level="WARNING"):
                reply = self.turn("budget 400")
            self.assertIn("300", reply)
            self.assertNotIn("Booked", reply)
            self.assertFalse(self.appointments())

    def test_yes_after_options_is_not_consent(self):
        self.turn("budget 800")
        self.assertIn("Which service", self.turn("yes"))
        self.turn("under 500")
        self.turn("yes please")
        self.assertEqual(self.draft["service"], "beard")
        self.assertFalse(self.draft["pending"])
        self.assertFalse(self.appointments())

    def test_speech_keeps_list_separators(self):
        self.assertEqual(spoken("Rs. 300, or Rs. 1,500."), "300 rupees, or 1500 rupees.")
