"""One-time Heart setup. Reuse verified downloads and pre-render a fixed greeting."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlretrieve

from tools import heart

BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = {
    heart.MODEL: "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
    heart.VOICES: "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}


def main():
    heart.ROOT.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=heart.ROOT) as folder:
        for path, digest in FILES.items():
            source = path
            if not source.exists():
                source = Path(folder) / path.name
                urlretrieve(BASE + path.name, source)
            if sha256(source.read_bytes()).hexdigest() != digest:
                raise SystemExit(f"Unexpected checksum for {source.name}. Check the model file.")
            if source != path:
                source.replace(path)
        heart.PREVIEW.write_bytes(heart.render(heart.GREETING))
    print("Ava's Heart voice is ready.")


if __name__ == "__main__":
    main()
