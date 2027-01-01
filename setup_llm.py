"""One-time installation of the optional local classifier weights."""
from hashlib import file_digest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlretrieve

from tools.understanding import SMALL_MODEL as MODEL

BASE = "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/"
SHA256 = "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"


def verify(path):
    with path.open("rb") as source:
        if file_digest(source, "sha256").hexdigest() != SHA256:
            raise SystemExit("Model checksum mismatch. Check the downloaded GGUF file.")


def main():
    MODEL.parent.mkdir(exist_ok=True)
    if MODEL.exists():
        verify(MODEL)
    else:
        with TemporaryDirectory(dir=MODEL.parent) as temp:
            download = Path(temp) / MODEL.name
            urlretrieve(BASE + MODEL.name, download)
            verify(download)
            download.rename(MODEL)
    print("Qwen is ready for offline use.")


if __name__ == "__main__":
    main()
