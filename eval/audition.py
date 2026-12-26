"""Run from the repo root with kokoro-onnx 0.7.0 and soundfile installed."""
import base64
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"
OUT = ROOT / "eval"
LINES = [
    "Hi! I'm Ava. How can I help?",
    "Oh, I'm sorry. Two o'clock is taken. Would four thirty work for you?",
    "Perfect, Priya! You're all booked for Saturday. See you then!",
]
VOICES = ["af_heart", "af_bella", "bf_emma"]


def comparison():
    cards = []
    for letter, voice in zip("ABC", VOICES):
        encoded = base64.b64encode((OUT / (voice + ".wav")).read_bytes()).decode()
        accent = "British" if voice.startswith("b") else "American"
        cards.append(f"""<article><b>{letter}</b><div><strong>{voice[3:].title()}</strong>
            <small>{accent} English</small></div>
            <audio aria-label="{voice}" controls src="data:audio/wav;base64,{encoded}"></audio></article>""")
    page = """<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>VoiceOps | Choose Ava's voice</title>
    <style>
    body{background:#f6f5ef;color:#193931;font:16px/1.5 system-ui;margin:5vh auto;max-width:740px;padding:16px}
    h1{font:normal clamp(34px,6vw,52px) Georgia;margin:16px 0}
    header{font-weight:650;font-size:13px;letter-spacing:2px;color:#176b58}
    article{display:flex;align-items:center;gap:18px;flex-wrap:wrap;padding:20px;background:white;
    border:1px solid #dce2db;border-radius:20px;margin:14px 0}
    b{background:#165b4d;color:white;border-radius:50%;padding:10px;width:24px;text-align:center}
    strong{font-size:19px}small{display:block;color:#50665e}
    audio{flex:1 1 300px;min-width:0}div{min-width:150px}
    p{margin:6px 0}footer{margin-top:25px}
    </style><header>VOICEOPS &nbsp; / &nbsp; OFFLINE AUDITION</header>
    <h1>Choose Ava’s voice</h1>
    <p>Listen for warmth in the greeting, the pause after “sorry” and how clearly each voice says the time.</p>"""
    page += "".join(cards) + "<footer><header>SHARED SCRIPT</header>"
    page += "".join(f"<p>{line}</p>" for line in LINES)
    page += """</footer><script>
    for(const player of document.querySelectorAll('audio')) player.onplay=()=>{
      for(const other of document.querySelectorAll('audio')) if(other!==player) other.pause();
    };
    </script></html>"""
    (MODELS / "Ava-voices.html").write_text(page, encoding="utf-8")


def main():
    start = perf_counter()
    model = Kokoro(str(MODELS / "kokoro-v1.0.int8.onnx"), str(MODELS / "voices-v1.0.bin"))
    print("Model load:", round(perf_counter() - start, 3), flush=True)
    results = []
    for voice in VOICES:
        lang = "en-gb" if voice.startswith("b") else "en-us"
        parts = []
        for line in LINES:
            start = perf_counter()
            samples, rate = model.create(line, voice=voice, lang=lang, speed=1.0)
            elapsed = perf_counter() - start
            if not np.isfinite(samples).all() or np.max(np.abs(samples)) < 0.02:
                raise ValueError("Missing or invalid audio")
            row = dict(voice=voice, line=line, generation=round(elapsed, 3),
                       duration=round(len(samples)/rate, 3))
            results.append(row)
            print(row, flush=True)
            parts.extend([samples, np.zeros(int(rate * 0.48))])
        clip = np.concatenate(parts[:-1])
        sf.write(OUT / (voice + ".wav"), clip * 0.91 / np.max(np.abs(clip)), rate)
    (MODELS / "audition.json").write_text(json.dumps(results, indent=2))
    comparison()


if __name__ == "__main__":
    main()
