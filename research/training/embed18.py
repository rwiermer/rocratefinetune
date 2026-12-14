"""Generate frozen features for article sentences."""

import json
import sys
from pathlib import Path

from safetensors.torch import save_file

from cratebench.training import identity, setup
from crateprep.evidence_adapter import vectors
from research.paths import DATA, MODELS


def run(base):
    if identity(base) != json.loads((MODELS / "bases.json").read_bytes())["large"]:
        raise ValueError("Wrong Qwen base")
    records = [
        json.loads(s)
        for s in (DATA / "articles/sentences.jsonl").read_text().splitlines()
    ]
    m, t = setup(base, True, 42)
    x = vectors(m, t, [r["text"] for r in records], progress=True)
    save_file(
        {"x": x},
        str(DATA / "articles/features.safetensors"),
        metadata={"hashes": json.dumps([r["sha256"] for r in records])},
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
