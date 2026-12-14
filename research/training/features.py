"""Store the frozen residual and MLP input only at constrained label decisions."""

import json
import os
import sys
import time
from pathlib import Path

import torch
from transformers import DynamicCache

from cratebench.learn import digest, load
from cratebench.selective import Decoder
from cratebench.training import identity, setup
from research.paths import DATA, MODELS


@torch.inference_mode()
def extract(part, reuse=None):
    torch.set_num_threads(5)
    base = Path("big")
    hashes = identity(base)
    assert hashes == json.loads((MODELS / "bases.json").read_text())["large"]
    original = load(DATA / "previous")
    existing = {r["id"] for r in original}
    from research.corpus.assemble import extra

    data = original if part == "previous" else extra(part)
    m, tok = setup(base, True, 42)
    torch.set_num_threads(5)
    m.eval()
    dec = Decoder(m, tok)
    inner = m.model
    down = inner.layers[-1].mlp.down_proj
    result = {}
    seen = {}

    def capture(name):
        def hook(module, args):
            seen[name] = args[0][ii, jj].detach().cpu().clone()

        return hook

    down.register_forward_pre_hook(capture("z"))
    inner.norm.register_forward_pre_hook(capture("r"))
    if reuse:
        cached = torch.load(reuse, weights_only=True)
        assert (
            part == "previous"
            and cached["base"] == hashes
            and cached["records"] == digest(original)
            and cached["n"] == 27
        )
        inner.layers = inner.layers[-1:]
    start = time.monotonic()
    for task in ("semantic", "flow"):
        examples = []
        for r in data:
            if r["task"] != task:
                continue
            ids = tok.encode(r["prompt"], add_special_tokens=False)
            positions = [len(ids) - 1]
            if task == "semantic":
                ids += dec.prefix[r["answer"].split("|")[0]]
                positions.append(len(ids) - 1)
            assert len(ids) <= 2048
            examples.append((r["id"], ids, positions))
        examples.sort(key=lambda x: len(x[1]))
        if not examples:
            continue
        common = os.path.commonprefix([i for k, i, j in examples])[
            : min(j[0] for k, i, j in examples)
        ]
        n = 0 if reuse else len(common)
        ii = jj = torch.tensor([0])
        if n:
            prefix = inner(torch.tensor([common]), use_cache=True).past_key_values
        for offset in range(0, len(examples), 16):
            b = examples[offset : offset + 16]
            ii = torch.tensor([idx for idx, (_, _, js) in enumerate(b) for j in js])
            jj = torch.tensor([j - n for _, _, js in b for j in js])
            if reuse:
                inputs = torch.nn.utils.rnn.pad_sequence(
                    [cached["features"][k][0][: len(i)] for k, i, _ in b],
                    batch_first=True,
                )
                inner(inputs_embeds=inputs, use_cache=False)
            else:
                cache = DynamicCache()
                if n:
                    for idx, (key, val) in enumerate(prefix):
                        cache.update(
                            key.expand(len(b), -1, -1, -1),
                            val.expand(len(b), -1, -1, -1),
                            idx,
                        )
                batch = torch.nn.utils.rnn.pad_sequence(
                    [torch.tensor(i[n:]) for _, i, _ in b], batch_first=True
                )
                inner(batch, past_key_values=cache, use_cache=True)
            count = len(b[0][-1])
            for idx, (key, _, _) in enumerate(b):
                result[key] = tuple(
                    seen[k][idx * count : (idx + 1) * count].clone() for k in ("z", "r")
                )
            if offset % 160 == 0:
                print(task, len(result), round(time.monotonic() - start, 1), flush=True)
    assert len(result) == len(data)
    torch.save(
        dict(features=result, base=hashes, records=digest(data)), part + "-branch.pt"
    )
    print("Completed", part, len(data), flush=True)


if __name__ == "__main__":
    extract(*sys.argv[1:])
