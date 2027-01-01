"""Offline, short-turn recognition. Never download a model on a request."""
import atexit
import json
import os
import re
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path
from threading import Lock

DEFAULT = Path(__file__).resolve().parents[1] / "models" / "vosk-model-small-en-in-0.4"
_lock = Lock()
WHISPER = DEFAULT.parent / "ggml-small-q5_1.bin"


def model_path():
    return Path(os.getenv("VOSK_MODEL_PATH") or DEFAULT)


def multilingual():
    return WHISPER.is_file() and find_spec("pywhispercpp") is not None


def english():
    return (model_path() / "am" / "final.mdl").is_file() and find_spec("vosk") is not None


def available():
    return english() or multilingual()


@lru_cache(maxsize=1)
def whisper():
    from pywhispercpp.model import Model
    return Model(str(WHISPER), language="", no_context=True, translate=False,
                 n_threads=3, print_progress=False, print_realtime=False)


# Release the native decoder before Python tears down pywhispercpp.
atexit.register(whisper.cache_clear)


@lru_cache(maxsize=1)
def load_model(path):
    from vosk import Model
    return Model(str(path))


def unreliable(text):
    # Reject broken decoder loops and isolated fragments, never guess booking details.
    return (not any(c.isalnum() for c in text)
            or len(text) > 500
            or bool(re.search(r"(.{1,40}?)\1{5,}", text))
            or (len(text) > 1 and sum(c.isalnum() for c in text) == 1
                and not any(c.isdigit() for c in text) and text.endswith("्")))


def trim_silence(audio):
    """Remove long quiet margins only. Keep 300 ms around speech and all internal pauses."""
    import numpy as np
    active = np.flatnonzero(np.abs(audio) >= 0.004)
    if not active.size:
        return audio
    return audio[max(0, active[0] - 4800):active[-1] + 4801]


def transcribe(pcm, mixed=False, language="auto", full=False):
    if mixed or not english():
        if not multilingual():
            raise RuntimeError("Multilingual model unavailable")
        import numpy as np
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        if len(audio) < 1600 or np.max(np.abs(audio)) < 0.005:
            return ""
        if not full:
            audio = trim_silence(audio)
        # 50 encoder frames per second, with room for trailing silence.
        # Short Hindi and mixed-language turns can fragment at 192 frames.
        minimum = 384 if language == "hi" else 192
        context = 0 if full else max(minimum, len(audio) // 320 + 96)
        with _lock:
            # The cached binding retains parameters between calls. Set every option each turn.
            segments = whisper().transcribe(audio, language="" if language == "auto" else language,
                                            audio_ctx=context, no_timestamps=True, temperature_inc=0.0)
            text = " ".join(s.text.strip() for s in segments).strip()
            return "" if unreliable(text) else text
    from vosk import KaldiRecognizer
    with _lock:
        model = load_model(model_path())
    recognizer = KaldiRecognizer(model, 16000)
    parts = []
    for offset in range(0, len(pcm), 8000):
        if recognizer.AcceptWaveform(pcm[offset:offset+8000]):
            parts.append(json.loads(recognizer.Result())["text"])
    parts.append(json.loads(recognizer.FinalResult())["text"])
    return " ".join(filter(None, parts))
