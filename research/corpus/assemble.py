"""Reconstruct the training set with the previous validation records intact."""

import json
import sys
from collections import Counter
from pathlib import Path

from cratebench.learn import audit, digest, example, load, save, suite
from research.paths import DATA


def extra(name):
    result = []
    for line in (DATA / "sources" / (name + ".jsonl")).read_text().splitlines():
        r = json.loads(line)
        x = example(
            *(
                r[k]
                for k in (
                    "project",
                    "revision",
                    "task",
                    "evidence",
                    "answer",
                    "origin",
                    "location",
                )
            )
        )
        x.update(id=r["id"], split="train")
        result.append(x)
    return result


def assemble(dest):
    original = load(DATA / "previous")
    added = extra("metadata") + extra("compendia")
    rows = original + added
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate ID")
    audit(rows)
    dest.mkdir()
    counts = {}
    for s in ("train", "validation"):
        group = [r for r in rows if r["split"] == s]
        counts[s] = dict(Counter(r["task"] for r in group))
        path = dest / (s + ".jsonl")
        if s == "validation":
            path.write_bytes((DATA / "previous" / path.name).read_bytes())
        else:
            path.write_text("".join(json.dumps(r) + "\n" for r in group))
    save(
        dest / "dataset.json",
        dict(
            counts=counts,
            sha256=digest(sorted(rows, key=lambda x: x["prompt"])),
            holdout_sha256=digest(suite("holdout")),
        ),
    )
    load(dest)
    print(counts)


if __name__ == "__main__":
    assemble(Path(sys.argv[1]))
