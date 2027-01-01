from unittest import TestCase
from unittest.mock import patch

import app
from tools import heart, speech, understanding


class WarmupTests(TestCase):
    def test_only_fixed_voice_clips_are_reused(self):
        with patch.object(heart, "_clips", {}), patch.object(heart, "render", return_value=b"wav") as render:
            for _ in range(2):
                heart.synthesize("Which service would you like?")
                heart.synthesize("Booking for Priya at noon")
            self.assertEqual(render.call_count, 3)
            self.assertEqual(list(heart._clips), ["Which service would you like?"])

    def test_optional_failure_does_not_block_other_models(self):
        with (
            patch.object(speech, "multilingual", return_value=True),
            patch.object(speech, "whisper", side_effect=RuntimeError),
            patch.object(understanding, "available", return_value=False),
            patch.object(understanding, "_load") as llm,
            patch.object(heart, "available", return_value=True),
            patch.object(heart, "engine") as engine,
            patch.object(speech, "english", return_value=False),
            self.assertLogs(level="ERROR"),
        ):
            app.warm_models()
        llm.assert_not_called()
        engine.assert_called_once()
