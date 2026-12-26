"""One-time download of the Indian English model into the ignored models folder."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlretrieve
from zipfile import ZipFile

from tools.speech import DEFAULT

DIGEST = "20663dcac4d5cb783a579c54d98339344a688e4ec6e1b4a4b059fd1235454cc7"


def main():
    if (DEFAULT / "am" / "final.mdl").exists():
        print("Voice model already installed.")
        return
    DEFAULT.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=DEFAULT.parent) as temp:
        archive = Path(temp) / "model.zip"
        urlretrieve(f"https://alphacephei.com/vosk/models/{DEFAULT.name}.zip", archive)
        if sha256(archive.read_bytes()).hexdigest() != DIGEST:
            raise SystemExit("Unexpected model archive. Check the source before installing.")
        with ZipFile(archive) as model:
            model.extractall(temp)
        (Path(temp) / DEFAULT.name).rename(DEFAULT)
    print("Installed", DEFAULT)


if __name__ == "__main__":
    main()
