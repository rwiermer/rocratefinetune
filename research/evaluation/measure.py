"""Calibration, then scoring on separate cases. Run from release root."""

import json
import sys
import time
from pathlib import Path

from cratebench.holdout import evaluate
from cratebench.learn import WORDS, digest, save
from cratebench.public import suite
from cratebench.selective import Decoder, check, fit_policy
from cratebench.training import restore
from crateprep.relations import classify, packet, parse, relation_prompt, supported
from crateprep.semantic import from_rules, semantic_prompt
from research.corpus.records import rows
from research.paths import DATA, MODELS


def validation():
    prior = {
        x["id"]: x
        for x in map(json.loads, (DATA / "prior.jsonl").read_text().splitlines())
    }
    for r in rows():
        if r["split"] != "validation":
            continue
        origin = prior[r["id"]]
        e = origin["evidence"]
        if r["task"] == "semantic":
            rules = from_rules(e)
            eligible = True
        else:
            lines = e["snippets"]
            name = "x.R" if origin["language"] == "R" else "x.py"
            parsed = parse(name, "\n".join(x[1] for x in lines).encode())
            rules = [WORDS[classify(name, e["target"], parsed)["rules"]]]
            eligible = supported(e["target"], lines)
        yield (
            "validation",
            r["id"],
            r["task"],
            r["prompt"],
            r["answer"].split("|"),
            rules,
            eligible,
        )


def probes():
    cases = []
    data = json.loads((DATA / "probes.json").read_text())
    for name, src, target, neg, pos in data:
        verb = (
            "both"
            if name == "two"
            else "write"
            if name in ["export", "doc", "output", "xml", "lines"]
            else "read"
        )
        for answer, text in [("none", neg), (verb, pos)]:
            p = parse(src, text.encode())
            rules = classify(src, target, p)
            _, lines = packet(src, target, p)
            assert lines and rules["model_eligible"]
            cases.append(
                dict(
                    id=name + "-" + answer,
                    task="flow",
                    prompt=relation_prompt(target, lines),
                    rules=WORDS[rules["rules"]],
                    eligible=True,
                    answer=answer,
                )
            )
    return cases


def test():
    for c in probes():
        yield (
            "stress",
            c["id"],
            "flow",
            c["prompt"],
            [c["answer"]],
            [c["rules"]],
            True,
        )
    prompts = []

    def capture(p):
        prompts.append(semantic_prompt(p))
        return ["unknown", "unknown"]

    for r, p in zip(evaluate(Path("snapshots"), True, capture), prompts, strict=True):
        fields = ["domain", "method"]
        yield (
            "holdout",
            r["id"],
            "semantic",
            p,
            [r[k + "_gold"] for k in fields],
            [r[k + "_prediction"] for k in fields],
            True,
        )
    for name, src, content, target, label in suite("challenge"):
        parsed = parse(src, content.encode())
        _, snip = packet(src, target, parsed)
        rules = classify(src, target, parsed)
        yield (
            "challenge",
            name,
            "flow",
            relation_prompt(target, snip),
            [WORDS[label]],
            [WORDS[rules["rules"]]],
            rules["model_eligible"],
        )
    for r in map(json.loads, (DATA / "uci.jsonl").read_text().splitlines()):
        e = [{"text": r[k]} for k in ("title", "abstract")]
        yield (
            "uci",
            r["id"],
            "semantic",
            semantic_prompt(e),
            [r["domain"], r["method"]],
            from_rules(e),
            True,
        )


def run(arm):
    import torch

    model, tok, version = restore(
        Path("qwen" if arm == "small" else "big"), MODELS / arm, True
    )
    torch.set_num_threads(5)
    dec = Decoder(model, tok)
    start = time.monotonic()

    def score(cases):
        output = []
        cases = list(cases)
        for task in ("flow", "semantic"):
            group = sorted(
                [c for c in cases if c[2] == task], key=lambda c: len(tok.encode(c[3]))
            )
            shared = dec.shared([c[3] for c in group])
            for j in range(0, len(group), 12):
                batch = group[j : j + 12]
                labels = dec.batch([c[3] for c in batch], task, shared)
                for i, (name, key, _, p, gold, rules, eligible) in enumerate(batch):
                    for k, field in enumerate(labels):
                        word, confidence = labels[field][i]
                        output.append(
                            dict(
                                suite=name,
                                id=key,
                                prompt_hash=digest(p),
                                field=field,
                                gold=gold[k],
                                rules=rules[k],
                                eligible=eligible,
                                prediction=word,
                                confidence=confidence,
                            )
                        )
                print(
                    arm,
                    task,
                    j + len(batch),
                    round(time.monotonic() - start, 1),
                    flush=True,
                )
        return output

    val = score(validation())
    policy = fit_policy(val, version)
    check(policy, version)
    save(MODELS / arm / "policy.json", policy)
    save(MODELS / arm / "validation.json", val)
    print(policy, flush=True)
    save(MODELS / arm / "test.json", score(test()))


if __name__ == "__main__":
    run(sys.argv[1])
