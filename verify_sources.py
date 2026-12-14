"""Verify extracted material against cached GitHub source archives without executing it."""

import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path
from crateprep.relations import sources


def verify(row, archive):
    path = row["location"]
    if archive.comment.decode() != row["revision"]:
        raise ValueError("Wrong GitHub revision")
    names = [n for n in archive.namelist() if n.partition("/")[2] == path]
    if len(names) != 1:
        raise ValueError("Ambiguous archive path")
    info = archive.getinfo(names[0])
    if info.file_size > 50_000_000:
        raise ValueError("Oversized source")
    raw = archive.read(info)
    if hashlib.sha256(raw).hexdigest() != row["source_sha256"]:
        raise ValueError("Source changed")
    ref = row["ref"]
    if row["task"] == "flow":
        lines = {
            prefix + "L" + str(j): line.strip()
            for prefix, text in sources(path, raw)
            for j, line in enumerate(text.splitlines(), 1)
        }
        expected = dict(target=row["evidence"]["target"], snippets=[[ref, lines[ref]]])
        if expected["target"] not in lines[ref]:
            raise ValueError("Target missing")
    elif path.endswith(".ipynb"):
        cell = json.loads(raw)["cells"][int(ref.removeprefix("cell")) - 1]
        if cell["cell_type"] != "markdown":
            raise ValueError("Expected Markdown")
        expected = [dict(text=" ".join("".join(cell["source"]).strip().split()))]
    else:
        start, end = map(int, re.fullmatch(r"L(\d+)-L(\d+)", ref).groups())
        expected = [dict(text=" ".join(raw.decode().splitlines()[start - 1 : end]))]
    if expected != row["evidence"]:
        raise ValueError("Evidence mismatch " + row["id"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path)
    folder = parser.parse_args().archives
    rows = list(
        map(
            json.loads,
            (Path(__file__).parent / "extension/sources.jsonl")
            .read_text()
            .splitlines(),
        )
    )
    for project in sorted({r["project"] for r in rows}):
        f = folder / (project.replace("/", "__") + ".zip")
        with zipfile.ZipFile(f) as z:
            for r in rows:
                if r["project"] == project:
                    verify(r, z)
    print(len(rows), "verified excerpts")


if __name__ == "__main__":
    main()
