"""Check GitHub ZIPs without extracting files or running repository code."""

import hashlib
import json
import sys
import zipfile
from pathlib import Path

from research.paths import RESULTS

P = RESULTS / "pilot"


def verify(source, archives):
    file = source["project"].replace("/", "__") + ".zip"
    path = next(p / file for p in archives if (p / file).exists())
    with zipfile.ZipFile(path) as z:
        if z.comment.decode() != source["revision"]:
            raise ValueError("Revision mismatch")
        files = {x.partition("/")[2]: x for x in z.namelist() if not x.endswith("/")}
        if "files" in source and len(files) != source["files"]:
            raise ValueError("Changed inventory")
        hashes = source["sha256"]
        if isinstance(hashes, str):
            hashes = {source["path"]: hashes}
        for name, h in hashes.items():
            raw = z.read(files[name])
            if hashlib.sha256(raw).hexdigest() != h:
                raise ValueError(name)
            if "snippets" in source:
                excerpts = source["snippets"]
                limit = 180
            else:
                excerpts = [
                    (e["location"], e["text"])
                    for e in source["evidence"]
                    if e["path"] == name
                ]
                limit = 175
            if excerpts:
                lines = raw.decode("utf-8-sig").splitlines()
                for loc, text in excerpts:
                    if lines[int(loc[1:]) - 1].strip()[:limit] != text:
                        raise ValueError(loc)


if __name__ == "__main__":
    sources = json.loads((P / "projects.json").read_text()) + list(
        map(json.loads, (P / "negative.jsonl").read_text().splitlines())
    )
    for r in sources:
        verify(r, list(map(Path, sys.argv[1:])))
    print("Verified", len(sources), "records")
