"""Use identical evidence, vocabulary and forced-label decisions across runtimes."""

import hashlib
import sys
from pathlib import Path

from cratebench.learn import save
from cratebench.selective import FIELDS, decide
from crateprep.ground import support
from research.corpus.crates import W, digest, read, semantic_prompt
from research.paths import MODELS

GGUF = "626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d"


def tuned(items, base):
    import torch

    from cratebench.selective import Decoder
    from cratebench.training import restore

    torch.set_num_threads(4)
    model, tok, _ = restore(base, MODELS / "balanced", True)
    dec = Decoder(model, tok)
    prompts = [semantic_prompt(r["packet"]) for r in items]
    shared = None
    order = sorted(range(len(items)), key=lambda i: len(tok.encode(prompts[i])))
    for j in range(0, len(order), 1):
        group = order[j : j + 1]
        results = dec.batch([prompts[i] for i in group], "semantic", shared)
        for k, index in enumerate(group):
            yield index, [results[f][k] for f in ("domain", "method")]
        print(j + len(group), flush=True)


def larger(items, path):
    import llama_cpp
    import numpy as np

    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != GGUF:
            raise ValueError("Wrong GGUF")
    llm = llama_cpp.Llama(
        model_path=str(path),
        n_ctx=2048,
        n_threads=5,
        n_threads_batch=5,
        n_batch=512,
        verbose=False,
    )

    def tokens(s):
        return llm.tokenize(s.encode(), add_bos=False, special=True)

    prompts = [tokens(semantic_prompt(r["packet"])) for r in items]
    for d in FIELDS["domain"]:
        for m in FIELDS["method"]:
            assert tokens(d + "|" + m) == tokens(d + "|") + tokens(m)

    def pick(field):
        words = FIELDS[field]
        ids = [tokens(s)[0] for s in words]
        assert len(set(ids)) == len(ids)
        logits = llm._ctx.get_logits()
        x = np.array([logits[i] for i in ids], dtype=float)
        p = np.exp(x - x.max())
        p /= p.sum()
        i = int(p.argmax())
        return words[i], float(p[i])

    for i, ids in enumerate(prompts):
        if len(ids) > 2028:
            raise ValueError("Context too large")
        llm.reset()
        llm.eval(ids)
        d = pick("domain")
        llm.eval(tokens(d[0] + "|"))
        yield i, [d, pick("method")]
        print(i + 1, flush=True)
    llm.close()


def run(folder, arm, path):
    items = [read(folder / (r["id"] + ".json")) for r in read(W / "projects.json")]
    out = []
    policy = read(MODELS / "balanced/policy.json")
    for i, labels in {"balanced": tuned, "3b": larger}[arm](items, path):
        row = items[i]
        assert digest(semantic_prompt(row["packet"])) == row["prompt_hash"]
        for (word, confidence), field, rule in zip(
            labels, ["domain", "method"], row["rules"], strict=True
        ):
            pred = word if row["packet"] else "unknown"
            selected = rule if rule != "unknown" else pred
            evidence = support(
                field,
                selected,
                row["packet"],
                "rules" if rule != "unknown" else "model",
            )
            grounded = selected if evidence else "unknown"
            result = {
                "id": row["id"],
                "prompt_hash": row["prompt_hash"],
                "field": field,
                "rule": rule,
                "model": pred,
                "confidence": confidence,
                "corroborated": grounded,
                "citations": [
                    {
                        "path": e["path"],
                        "location": e["location"],
                        "sha256": e["sha256"],
                    }
                    for e in evidence
                ],
            }
            if arm == "balanced":
                result["deployed"] = (
                    grounded
                    if rule != "unknown"
                    else decide(field, grounded, confidence, policy)
                )
            out.append(result)
    save(W / (arm + ".json"), sorted(out, key=lambda r: (r["id"], r["field"])))


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]))
