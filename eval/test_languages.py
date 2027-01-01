import unittest
from unittest.mock import patch

from eval import test_conversation
from tools.languages import spoken_hi


class LanguageTests(unittest.TestCase):
    setUp = test_conversation.VoiceTests.setUp
    appointments = test_conversation.VoiceTests.appointments

    def ask(self, message, mode="auto", endpoint="/call/turn"):
        response = self.client.post(endpoint, json={
            "message": message, "draft": self.draft, "language": mode})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.draft = data["draft"]
        return data

    def test_hindi_confirmation_only(self):
        self.assertIn("खाली", self.ask("मुझे सोमवार को हेयरकट चाहिए")["reply"])
        self.assertIn("साढ़े ग्यारह", self.ask("दूसरा")["speech"])
        self.assertIn("अमन", self.ask("मेरा नाम अमन है")["reply"])
        self.ask("हाँ")
        self.ask("क्या बुकिंग पक्की करो बोलना है")
        self.assertFalse(self.appointments())
        self.assertIn("APT-", self.ask("बुकिंग पक्की करो")["reply"])
        self.ask("बुकिंग पक्की करो")
        self.assertEqual(len(self.appointments()), 1)

    def test_switch_preserves_pending(self):
        self.ask("haircut monday")
        self.ask("do baje")
        result = self.ask("Aman")
        self.assertIn("confirm kar do", result["reply"])
        self.assertIn("दोपहर दो बजे", result["speech"])
        for cmd, lang in [("हिंदी में बोलो", "hi"), ("speak English", "en"),
                          ("hinglish please", "hinglish")]:
            self.assertEqual(self.ask(cmd)["language"], lang)
            self.assertTrue(self.draft["pending"])
            self.assertEqual(self.draft["name"], "Aman")
        self.assertFalse(self.appointments())
        self.assertIn("APT-", self.ask("confirm kar do")["reply"])

    def test_chat_facts_and_manual_override(self):
        self.assertIn("Sunday", self.ask("kab khulte ho", endpoint="/chat")["reply"])
        self.assertIn("महिलाओं", self.ask("haircut kitne ka hai", "hi", "/chat")["reply"])
        self.assertIn("बेसमेंट", self.ask("पार्किंग")["reply"])
        self.assertIn("UPI", self.ask("भुगतान")["reply"])
        self.assertIn("Hi!", self.ask("नमस्ते", "en")["reply"])
        self.assertIn("300", self.ask("मेरा बजट 900 है")["reply"])

    def test_cancel_and_pause(self):
        self.ask("सोमवार को हेयरकट")
        self.assertTrue(self.ask("रुको")["draft"]["paused"])
        self.assertFalse(self.ask("जारी रखो")["draft"]["paused"])
        self.assertFalse(self.ask("रद्द करो")["draft"]["service"])
        self.assertFalse(self.appointments())

    def test_local_audio(self):
        phrase = spoken_hi("समय 2027-01-04 11:30 AM")
        self.assertEqual(phrase, "समय 4 जनवरी 2027 सुबह साढ़े ग्यारह बजे")
        with patch("tools.heart.available", return_value=True), patch("tools.heart.engine") as engine:
            engine.return_value.create.return_value = ([0.0] * 200, 24000)
            out = self.client.post("/tts", json={"text": phrase})
            self.assertEqual(out.headers["x-tts"], "hf_alpha")
            engine.return_value.create.assert_called_once_with(phrase, voice="hf_alpha", lang="hi", speed=1.0)
