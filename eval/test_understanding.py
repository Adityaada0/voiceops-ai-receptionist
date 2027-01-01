"""Exercise the optional classifier contract without downloading weights."""
import os
from unittest import TestCase
from unittest.mock import patch

from tools import understanding
from tools.conversation import Turn, respond
from tools.rag_tool import local_answer


class UnderstandingTests(TestCase):
    def test_at_home_visits_match_the_salon_policy(self):
        with patch.dict(os.environ, VOICEOPS_LLM="off"):
            policy = local_answer("home service")["context"]
            self.assertTrue(policy)
            for question in ("Could you come over to my house?", "Can a barber visit our hotel?"):
                self.assertEqual(local_answer(question)["context"], policy)
            self.assertFalse(local_answer("Can a plumber visit my flat?")["context"])

    def test_only_supported_and_grounded_suggestions(self):
        for label in ("confirm booking", "2:00 PM", "evening", "later", None):
            with patch.object(understanding, "_label", return_value=label):
                self.assertIsNone(understanding.scheduling("Can you fit me in?"))
        with patch.object(understanding, "_label") as infer:
            self.assertIsNone(understanding.scheduling("yeah go ahead"))
            infer.assert_not_called()

    def test_direct_match_skips_model(self):
        with patch.object(understanding, "classify") as infer:
            self.assertIn("10:00 AM", local_answer("Opening hours")["answer"])
            infer.assert_not_called()

    def test_disabled(self):
        with patch.dict(os.environ, VOICEOPS_LLM="off"), patch.object(understanding, "_load") as load:
            self.assertEqual(local_answer("How late can I come in?")["source"], "fallback")
            load.assert_not_called()

    def test_grounded_lookup(self):
        with patch.object(understanding, "available", return_value=True), patch.object(understanding, "_load") as load:
            infer = load.return_value.create_completion
            infer.return_value = {"choices": [{"text": "hours"}]}
            result = local_answer("How late can I come in?")
            self.assertEqual(result["source"], "local_qwen_faq")
            self.assertIn("8:00 PM", result["answer"])
            self.assertEqual(local_answer("What is the weather?")["source"], "fallback")
            infer.return_value = {"choices": [{"text": "book_appointment"}]}
            self.assertEqual(local_answer("Make me a reservation")["source"], "fallback")
            infer.side_effect = RuntimeError("Unreadable model")
            with self.assertLogs(level="WARNING"):
                self.assertEqual(local_answer("How late can I come in?")["source"], "fallback")

    def test_call_faq_cannot_confirm(self):
        with patch.object(understanding, "classify", return_value="first visit"), patch(
            "tools.conversation.book_appointment"
        ) as book:
            result = respond(Turn(message="Any discounts for newcomers?"))
            self.assertIn("20%", result["reply"])
            self.assertFalse(result["draft"].pending)
            self.assertEqual(result["draft"].name, "")
            book.assert_not_called()

    def test_unrelated_guesses(self):
        for label, message in [("address", "What's the capital of France?"),
                               ("home service", "Can you order me a pizza?")]:
            with patch.object(understanding, "classify", return_value=label):
                self.assertEqual(local_answer(message)["source"], "fallback")
