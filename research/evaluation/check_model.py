"""Small single-example verification against full constrained generation."""

import sys
from pathlib import Path

import torch

from cratebench.selective import Decoder
from cratebench.training import classify, restore
from research.corpus.records import rows
from research.paths import MODELS


def compare(arm):
    model, tok, _ = restore(
        Path("qwen" if arm == "small" else "big"), MODELS / arm, True
    )
    torch.set_num_threads(3)
    dec = Decoder(model, tok)
    for task in ("semantic", "flow"):
        batch = [
            r["prompt"]
            for r in rows()
            if r["split"] == "validation" and r["task"] == task
        ][:2]
        for p in batch:
            ref = classify(model, tok, p, task)
            selected = "|".join(
                results[0][0] for results in dec.batch([p], task).values()
            )
            print(arm, task, ref, selected, flush=True)
            assert ref == selected


if __name__ == "__main__":
    compare(sys.argv[1])
