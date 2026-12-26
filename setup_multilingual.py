"""Download the optional multilingual whisper.cpp weights once."""
import hashlib
from pathlib import Path
from urllib.request import urlretrieve

MODEL = Path(__file__).resolve().parent / "models" / "ggml-small-q5_1.bin"
SHA256 = "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb"

if __name__ == "__main__":
    MODEL.parent.mkdir(exist_ok=True)
    temp = MODEL.with_suffix(".part")
    urlretrieve("https://huggingface.co/ggerganov/whisper.cpp/resolve/main/" + MODEL.name, temp)
    with temp.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA256:
            raise ValueError("Whisper download failed verification")
    temp.replace(MODEL)
    print("Ready:", MODEL)
