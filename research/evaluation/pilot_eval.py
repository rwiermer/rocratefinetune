"""Score additional calibration negatives and three nested documentation contexts."""

import csv
import json
from pathlib import Path

from cratebench.learn import digest, save
from cratebench.selective import Decoder, decide, fit_policy
from cratebench.training import restore
from crateprep.ground import support
from crateprep.relations import classify, parse, relation_prompt, supported
from crateprep.semantic import from_rules, semantic_prompt
from research.paths import MODELS, RESULTS

P = RESULTS / "pilot"
A = MODELS / "balanced"


def read(p):
    return json.loads(p.read_text())


def run():
    import torch

    torch.set_num_threads(4)
    m, t, v = restore(Path("big"), A, True)
    dec = Decoder(m, t)
    negative = []
    for r in map(json.loads, (P / "negative.jsonl").read_text().splitlines()):
        lines = r["snippets"]
        assert supported(r["target"], lines)
        assert (
            classify(
                r["path"],
                r["target"],
                parse(r["path"], "\n".join(x[1] for x in lines).encode()),
            )["rules"]
            == "N"
        )
        negative.append(relation_prompt(r["target"], lines))
    predictions = dec.batch(negative, "flow")["access"]
    extra = [
        dict(
            suite="validation",
            id="negative-" + str(i),
            prompt_hash=digest(p),
            field="access",
            gold="none",
            eligible=True,
            rules="none",
            prediction=y,
            confidence=c,
        )
        for i, (p, (y, c)) in enumerate(zip(negative, predictions, strict=True))
    ]
    save(P / "negative-predictions.json", extra)
    policy = fit_policy(read(A / "validation.json") + extra, v)
    save(A / "policy-pilot.json", policy)
    print(policy, flush=True)
    results = []
    projects = read(P / "projects.json")
    for stage in ["heading", "readme", "code"]:
        packets = [
            r["evidence"][:1]
            if stage == "heading"
            else [
                e for e in r["evidence"] if stage == "code" or e["path"] == "README.md"
            ]
            for r in projects
        ]
        pred = dec.batch([semantic_prompt(packet) for packet in packets], "semantic")
        for i, (row, packet) in enumerate(zip(projects, packets)):
            for f, rule in zip(["domain", "method"], from_rules(packet)):
                y, c = pred[f][i]
                selected = rule if rule != "unknown" else decide(f, y, c, policy)
                proof = support(
                    f, selected, packet, "rules" if rule != "unknown" else "model"
                )
                results.append(
                    dict(
                        project=row["project"],
                        context=stage,
                        field=f,
                        reference=row[f],
                        prediction=y,
                        confidence=c,
                        rule=rule,
                        grounded=selected if proof else "unknown",
                        citation=" ".join(
                            z["path"] + ":" + z["location"] for z in proof
                        ),
                        prompt_hash=digest(semantic_prompt(packet)),
                    )
                )
    with (P / "contexts.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=results[0])
        w.writeheader()
        w.writerows(results)


if __name__ == "__main__":
    run()
