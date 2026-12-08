"""Fetch pinned model artifacts at build/install time and verify the SHA-256 checksums."""

import argparse
import hashlib
import shutil
import time
from pathlib import Path
from urllib.request import urlopen

REPOSITORY = "Xenova/distilbert-base-multilingual-cased-sentiments-student"
REVISION = "9d9ac661fd7b0b48535a1fc99b20ae6947629e65"
FILES = {
    "config.json": "89c0158e3725d30d852258638c64057228ff93d676f2c3e22ac20025a89653c7",
    "tokenizer.json": "a4a4fa4b10a2a40361529954532f10257fda53cb22177554a862bcc661b7e4d8",
    "onnx/model_quantized.onnx": "9570fdd726d952dbaf559ba0b9f38a523554f08a8038d62d9263a90dcbb3cd3e",
}


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fetch(directory, verify_only):
    if not verify_only:
        directory.mkdir(parents=True, exist_ok=True)
    for relative_path, expected in FILES.items():
        target = directory / Path(relative_path).name
        if target.is_file() and checksum(target) == expected:
            print(f"Verified {target.name}")
            continue
        if verify_only:
            raise ValueError(f"Missing or invalid artifact: {target}")
        temporary = target.with_suffix(target.suffix + ".part")
        url = f"https://huggingface.co/{REPOSITORY}/resolve/{REVISION}/{relative_path}"
        for attempt in range(3):
            try:
                with urlopen(url, timeout=40) as response, temporary.open("wb") as output:
                    shutil.copyfileobj(response, output)
                if checksum(temporary) != expected:
                    raise ValueError(f"Unexpected checksum: {target.name}")
                temporary.replace(target)
                print(f"Fetched and verified {target.name}")
                break
            except (OSError, ValueError):
                if attempt == 2:
                    raise
                time.sleep(2**attempt)
            finally:
                temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=Path("models"))
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    fetch(args.directory, args.verify_only)
