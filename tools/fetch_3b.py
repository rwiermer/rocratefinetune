"""Obtain the pinned GGUF for the larger comparison arm."""

import hashlib
import sys
import tempfile
import urllib.request
from pathlib import Path

from research.evaluation.compare_models import GGUF

REV = "7dabda4d13d513e3e842b20f0d435c732f172cbe"
FILE = "qwen2.5-3b-instruct-q4_k_m.gguf"
URL = f"https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/{REV}/{FILE}"


def fetch(path):
    if path.exists():
        raise FileExistsError(path)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        target = Path(tmp) / FILE
        h = hashlib.sha256()
        with urllib.request.urlopen(URL, timeout=240) as src, target.open("wb") as out:
            while chunk := src.read(1024 * 1024):
                if out.tell() + len(chunk) > 2104932768:
                    raise ValueError("Unexpected model length")
                h.update(chunk)
                out.write(chunk)
        if h.hexdigest() != GGUF:
            raise ValueError("Model digest mismatch")
        target.rename(path)


if __name__ == "__main__":
    fetch(Path(sys.argv[1] if len(sys.argv) > 1 else FILE))
