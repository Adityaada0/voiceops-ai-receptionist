"""Offline Kokoro speech. Share one CPU model and serialize synthesis."""
from functools import lru_cache
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
import re
from threading import Lock

from tools.languages import DEV

ROOT = Path(__file__).resolve().parents[1] / "models"
MODEL = ROOT / "kokoro-v1.0.int8.onnx"
VOICES = ROOT / "voices-v1.0.bin"
GREETING = "Hi! I'm Ava. How can I help?"
PREVIEW = ROOT / "heart-greeting.wav"
_lock = Lock()


def available():
    return (MODEL.is_file() and VOICES.is_file()
            and all(find_spec(pkg) is not None for pkg in ("kokoro_onnx", "soundfile")))


@lru_cache(maxsize=1)
def engine():
    from kokoro_onnx import Kokoro
    return Kokoro(str(MODEL), str(VOICES))


def render(text):
    import soundfile
    # Heart pauses between dotted initials and pronounces plain "AM" like "I am".
    text = re.sub(r"\b([ap])\.m\b", lambda m: "eigh em" if m[1] == "a" else "pee em", text)
    voice, lang = ("hf_alpha", "hi") if DEV.search(text) else ("af_heart", "en-us")
    samples, rate = engine().create(text, voice=voice, lang=lang, speed=1.0)
    buf = BytesIO()
    soundfile.write(buf, samples, rate, format="WAV", subtype="PCM_16")
    return buf.getvalue()


@lru_cache(maxsize=1)
def greeting():
    if PREVIEW.is_file():
        return PREVIEW.read_bytes()
    return render(GREETING)


FIXED = frozenset({
    "Which service would you like?",
    "Which service would you like me to check?",
    "Please give me one choice at a time.",
    "There's nothing to confirm yet.",
    "I've cleared the request. No appointment was changed.",
})
_clips = {}


def synthesize(text):
    with _lock:
        if text == GREETING:
            return greeting()
        if text not in FIXED:
            return render(text)
        if text not in _clips:
            _clips[text] = render(text)
        return _clips[text]
