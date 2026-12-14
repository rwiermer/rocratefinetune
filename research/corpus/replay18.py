"""Refetch only the selected articles and verify their exact content digests."""

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

from research.corpus.mine18 import build
from research.paths import DATA


def run(folder):
    folder.mkdir(exist_ok=True, parents=True)
    manifest = (DATA / "articles/sources.json").read_bytes()
    if any(
        p.stem not in {r["pmcid"] for r in json.loads(manifest)}
        for p in folder.glob("PMC*.xml")
    ):
        raise ValueError("Use a dedicated cache directory")
    for record in json.loads(manifest):
        target = folder / (record["pmcid"] + ".xml")
        if target.exists():
            data = target.read_bytes()
        else:
            with urllib.request.urlopen(record["url"], timeout=90) as response:
                data = response.read(8000000)
        if hashlib.sha256(data).hexdigest() != record["xml_sha256"]:
            raise ValueError("Source revision changed for " + record["pmcid"])
        if not target.exists():
            target.write_bytes(data)
    (folder / "manifest.json").write_bytes(manifest)
    build(folder)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
