import unittest
from unittest.mock import patch
from types import SimpleNamespace

from tools import speech
from eval import test_conversation


class MicTest(unittest.TestCase):
    setUp = test_conversation.VoiceTests.setUp

    def test_only_quiet_edges_trimmed(self):
        import numpy as np
        audio = np.zeros(48000, dtype=np.float32)
        audio[16000] = audio[32000] = 0.1
        np.testing.assert_array_equal(speech.trim_silence(audio), audio[11200:36801])

    def test_mic_hint_and_retry(self):
        with patch("tools.speech.available", return_value=True), patch("tools.speech.transcribe", return_value="hello") as decode:
            headers = {"content-type": "application/octet-stream"}
            for lang in ("en", "hi", "auto"):
                r = self.client.post("/transcribe?mixed=true&full=true&language=" + lang,
                                     content=b"12", headers=headers)
                self.assertEqual(r.json(), {"text": "hello"})
                decode.assert_called_with(b"12", True, lang, True)
            self.assertEqual(self.client.post("/transcribe?language=xx", content=b"12",
                                              headers=headers).status_code, 422)

    def test_reset_decoder_and_drop_loops(self):
        with patch("tools.speech.multilingual", return_value=True), patch("tools.speech.whisper") as model:
            decode = model.return_value.transcribe
            decode.return_value = [SimpleNamespace(text="confirm " * 12)]
            audio = b"12" * 16000
            self.assertEqual(speech.transcribe(audio, True, "hi", True), "")
            self.assertEqual(decode.call_args.kwargs["language"], "hi")
            self.assertEqual(decode.call_args.kwargs["audio_ctx"], 0)
            decode.return_value = [SimpleNamespace(text="दो")]
            self.assertEqual(speech.transcribe(audio, True, "hi"), "दो")
            self.assertEqual(decode.call_args.kwargs["audio_ctx"], 384)
            decode.return_value = [SimpleNamespace(text="two pm")]
            self.assertEqual(speech.transcribe(audio, True), "two pm")
            self.assertEqual(decode.call_args.kwargs["language"], "")
            self.assertEqual(decode.call_args.kwargs["audio_ctx"], 192)
            self.assertTrue(speech.unreliable("व्"))
            self.assertFalse(speech.unreliable("दो"))
