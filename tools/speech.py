"""Offline, short-turn recognition. Never download a model on a request."""
import json
import os
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path
from threading import Lock

DEFAULT = Path(__file__).resolve().parents[1] / "models" / "vosk-model-small-en-in-0.4"
_lock = Lock()


def model_path():
    return Path(os.getenv("VOSK_MODEL_PATH") or DEFAULT)


def available():
    return (model_path() / "am" / "final.mdl").is_file() and find_spec("vosk") is not None


@lru_cache(maxsize=1)
def load_model(path):
    from vosk import Model
    return Model(str(path))


def transcribe(pcm):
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
