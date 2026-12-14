"""Explicit, digest-checked base downloads. Run from release root."""

import argparse
import hashlib
import json
import shutil
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = {
    "small": ("qwen", "0.5", "7ae557604adf67be50417f59c2c2f167def9a775"),
    "large": ("big", "1.5", "989aa7980e4cf806f80c7fef2b1adb7bc71aa306"),
}


def get(arm):
    dest, size, revision = MODELS[arm]
    base = f"https://huggingface.co/Qwen/Qwen2.5-{size}B-Instruct/resolve/{revision}/"
    out = Path(dest)
    out.mkdir(exist_ok=True)
    hashes = json.loads((ROOT / "models/bases.json").read_text())[arm]
    for name, expected in hashes.items():
        if Path(name).name != name:
            raise ValueError(name)
        path = out / name
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            candidate = path if path.exists() else Path(tmp) / name
            if candidate != path:
                with (
                    urllib.request.urlopen(base + name, timeout=600) as src,
                    candidate.open("xb") as f,
                ):
                    shutil.copyfileobj(src, f)
            with candidate.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                    raise ValueError(f"Checksum failed for {path}")
            if candidate != path:
                candidate.replace(path)
        print("Verified", path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=MODELS)
    get(parser.parse_args().arm)
