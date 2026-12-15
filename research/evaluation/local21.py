"""One offline CPU benchmark per process. Only public UCI prompts are accepted."""

import argparse
import hashlib
import json
import statistics
import time
from pathlib import Path

from cratebench.learn import digest
from cratebench.selective import Decoder, FIELDS
from crateprep import offline
from crateprep.semantic import semantic_prompt
from research.paths import DATA, MODELS

GGUF = {
    "0.5b": "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db",
    "1.5b": "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
    "3b": "626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d",
}


def prompts():
    items = {}
    for line in (DATA / "uci.jsonl").read_text().splitlines():
        row = json.loads(line)
        prompt = semantic_prompt([{"text": row[k]} for k in ("title", "abstract")])
        items[digest(prompt)] = prompt
    archive = json.loads((MODELS / "balanced/test.json").read_text())
    if set(items) != {r["prompt_hash"] for r in archive if r["suite"] == "uci"}:
        raise ValueError("UCI prompts differ from the frozen benchmark")
    return items


def quantized(path, size):
    import llama_cpp

    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != GGUF[size]:
            raise ValueError("GGUF checksum mismatch")
    model = llama_cpp.Llama(model_path=str(path), n_ctx=2048, n_threads=5,
                            n_threads_batch=5, n_batch=512, verbose=False)

    def tokens(text):
        return model.tokenize(text.encode(), add_bos=False, special=True)

    def pick(field):
        ids = [tokens(label)[0] for label in FIELDS[field]]
        if len(set(ids)) != len(ids):
            raise ValueError("Ambiguous label tokens")
        logits = model._ctx.get_logits()
        return FIELDS[field][max(range(len(ids)), key=lambda i: logits[ids[i]])]

    def predict(prompt):
        model.reset()
        model.eval(tokens(prompt))
        domain = pick("domain")
        model.eval(tokens(domain + "|"))
        return [domain, pick("method")]

    return predict


def bf16(path, tuned):
    import torch
    from cratebench.training import restore, identity

    if identity(path) != json.loads((MODELS / "bases.json").read_text())["large"]:
        raise ValueError("Wrong 1.5B base")
    model, tok, _ = restore(path, MODELS / "balanced" if tuned else None, True)
    torch.set_num_threads(5)
    decoder = Decoder(model, tok)

    def predict(prompt):
        result = decoder.batch([prompt], "semantic")
        return [result[field][0][0] for field in ("domain", "method")]

    return predict


def main():
    import resource
    import sys

    if sys.platform != "linux":
        raise SystemExit("Use Linux for comparable peak RSS measurements")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=[*GGUF, "base", "balanced"])
    parser.add_argument("weights", type=Path)
    parser.add_argument("--count", type=int, default=48)
    offline.add_option(parser)
    args = parser.parse_args()
    if offline.requested(args):
        offline.restrict()
    items = prompts()
    if not 1 <= args.count <= len(items):
        parser.error("count outside the UCI corpus")
    start = time.perf_counter()
    if args.arm in GGUF:
        predict = quantized(args.weights, args.arm)
    else:
        predict = bf16(args.weights, args.arm == "balanced")
    setup = time.perf_counter() - start
    times, labels = [], {}
    for key in sorted(items)[:args.count]:
        start = time.perf_counter()
        labels[key] = predict(items[key])
        times.append(round(time.perf_counter() - start, 4))
    print(json.dumps(dict(arm=args.arm, setup_s=round(setup, 3),
                          median_s=statistics.median(times), seconds=times,
                          peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                          labels=labels), indent=2))


if __name__ == "__main__":
    main()
