"""Reproduce the cached Qwen evidence vectors from pinned snapshots."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

from cratebench.public import acquire, unpack
from crateprep.evidence_adapter import vectors
from research.paths import DATA, MODELS, RESULTS


def read(p):
    return json.loads(p.read_bytes())


def prior(cache, offline):
    sources = {
        x["id"]: x
        for x in read(RESULTS / "whole/projects.json")
        + read(RESULTS / "transfer15.json")
    }
    labels = read(RESULTS / "science/labels.json")
    with tempfile.TemporaryDirectory() as td:
        for name in sorted({x["project"] for x in labels}):
            r = sources[name]
            target = Path(td) / name
            if (
                unpack(
                    acquire(r, cache, offline), target, r["commit"], allow_branch=True
                )
                != r["tree_sha256"]
            ):
                raise ValueError(name)
        for x in labels:
            text = (
                (Path(td) / x["project"] / x["path"])
                .read_text()
                .splitlines()[x["line"] - 1]
                .strip()
            )
            if hashlib.sha256(text.encode()).hexdigest() != x["sha256"]:
                raise ValueError(x)
            x.update(text=text, split="pilot")
    return labels


def run(base, cache, out, offline):
    from safetensors.torch import save_file

    from cratebench.training import identity, setup

    if identity(base) != read(MODELS / "bases.json")["large"]:
        raise ValueError("Wrong Qwen base")
    data = [
        json.loads(line)
        for line in (DATA / "evidence/passages.jsonl").read_text().splitlines()
    ]
    data = [r for r in data if r["split"] != "blind"] + prior(cache, offline)
    m, t = setup(base, True, 42)
    x = vectors(m, t, [r["text"] for r in data], progress=True)
    save_file(
        {"x": x}, str(out), metadata={"hashes": json.dumps([r["sha256"] for r in data])}
    )


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    for k in ("base", "cache", "out"):
        a.add_argument(k, type=Path)
    a.add_argument("--offline", action="store_true")
    run(**vars(a.parse_args()))
