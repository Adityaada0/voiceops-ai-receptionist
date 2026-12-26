"""Offline, short-turn recognition. Never download a model on a request."""
import json
import os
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


@lru_cache(maxsize=1)
def load_model(path):
    from vosk import Model
    return Model(str(path))


def transcribe(pcm, mixed=False):
    if mixed or not english():
        if not multilingual():
            raise RuntimeError("Multilingual model unavailable")
        import numpy as np
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        if len(audio) < 1600 or np.max(np.abs(audio)) < 0.005:
            return ""
        # 50 encoder frames per second, with room for trailing silence.
        context = max(192, len(audio) // 320 + 96)
        with _lock:
            segments = whisper().transcribe(audio, audio_ctx=context, temperature_inc=0.0)
            return " ".join(s.text.strip() for s in segments).strip()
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
