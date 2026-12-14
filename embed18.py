"""Generate frozen features for article sentences."""

import sys, json
from pathlib import Path
from cratebench.training import setup, identity
from crateprep.evidence_adapter import vectors
from safetensors.torch import save_file

ROOT = Path(__file__).parent


def run(base):
    if identity(base) != json.loads((ROOT / "bases.json").read_bytes())["large"]:
        raise ValueError("Wrong Qwen base")
    records = [
        json.loads(s)
        for s in (ROOT / "articles/sentences.jsonl").read_text().splitlines()
    ]
    m, t = setup(base, True, 42)
    x = vectors(m, t, [r["text"] for r in records], progress=True)
    save_file(
        {"x": x},
        str(ROOT / "articles/features.safetensors"),
        metadata={"hashes": json.dumps([r["sha256"] for r in records])},
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
