"""Refit the classifier on description and full-text features. Compare two fixed models."""

import collections
import hashlib
import json

import torch
from safetensors import safe_open
from safetensors.torch import load_file, save_file

from crateprep.evidence_adapter import ROLES, head
from research.paths import DATA, RESULTS, ROOT
from research.training.train17 import metrics

A = DATA / "articles"
E = DATA / "evidence"


def rows(p):
    return [json.loads(s) for s in p.read_text().splitlines()]


def features(path, records):
    with safe_open(str(path), framework="pt") as f:
        if json.loads(f.metadata()["hashes"]) != [r["sha256"] for r in records]:
            raise ValueError("vector order or hashes differ")
        x = f.get_tensor("x")
        if x.shape != (len(records), 3072) or not torch.isfinite(x).all():
            raise ValueError("invalid features")
        return x


def evaluate(state, x, data):
    net = head()
    params = state.copy()
    z = (x - params.pop("center")) / params.pop("scale")
    net.load_state_dict(params)
    with torch.no_grad():
        pred = [ROLES[i] for i in net.eval()(z).argmax(1).tolist()]
    report = {}
    for key in ("articles", "descriptions", "pilot"):
        ids = [
            i for i, r in enumerate(data) if r["split"] == "test" and r["origin"] == key
        ]
        y = [
            data[i]["finding"] if key == "pilot" else data[i]["role"] == "finding"
            for i in ids
        ]
        p = [pred[i] == "finding" for i in ids]
        report[key] = metrics(y, p, [True, False])["classes"][True]
        if key != "pilot":
            active = [k for k in ROLES if any(data[i]["role"] == k for i in ids)]
            report[key]["roles"] = metrics(
                [data[i]["role"] for i in ids], [pred[i] for i in ids], active
            )
    hard = [
        i for i, r in enumerate(data) if r.get("hard_negative") and r["split"] == "test"
    ]
    report["hard_negatives"] = dict(
        n=len(hard), false_positives=sum(pred[i] == "finding" for i in hard)
    )
    return report, pred


def run():
    torch.manual_seed(1801)
    torch.set_num_threads(3)
    old = [
        dict(r, origin="descriptions")
        for r in rows(E / "passages.jsonl")
        if r["split"] != "blind"
    ]
    pilot = [
        dict(r, origin="pilot", split="test")
        for r in json.loads((RESULTS / "science/labels.json").read_bytes())
    ]
    new = [dict(r, origin="articles") for r in rows(A / "sentences.jsonl")]
    data = old + pilot + new
    if len({r["sha256"] for r in data}) != len(data) or any(
        hashlib.sha256(r["text"].encode()).hexdigest() != r["sha256"] for r in old + new
    ):
        raise ValueError("duplicate or changed passage")
    if len({(r["pmcid"], r["split"]) for r in new}) != len({r["pmcid"] for r in new}):
        raise ValueError("split leakage")
    x = torch.cat(
        [
            features(E / "vectors.safetensors", old + pilot),
            features(A / "features.safetensors", new),
        ]
    )
    train = [i for i, r in enumerate(data) if r["split"] == "train"]
    dev = [
        [i for i, r in enumerate(data) if r["split"] == "dev" and r["origin"] == key]
        for key in ("descriptions", "articles")
    ]
    if not all(dev):
        raise ValueError("missing development data")
    y = torch.tensor([ROLES.index(r["role"]) if "role" in r else -1 for r in data])
    center = x[train].mean(0)
    scale = x[train].std(0).clamp(min=1e-5)
    z = (x - center) / scale
    net = head()
    opt = torch.optim.AdamW(net.parameters(), lr=0.0006)
    loss = torch.nn.CrossEntropyLoss(weight=y[train].bincount().float() ** -0.65)
    best = float("inf")
    for epoch in range(32):
        net.train()
        for i in torch.tensor(train)[torch.randperm(len(train))].split(64):
            opt.zero_grad()
            loss(net(z[i]), y[i]).backward()
            opt.step()
        with torch.no_grad():
            net.eval()
            v = sum(loss(net(z[i]), y[i]).item() for i in dev) / 2
            if v < best:
                best = v
                choice = epoch + 1
                state = dict(
                    center=center,
                    scale=scale,
                    **{k: t.clone() for k, t in net.state_dict().items()},
                )
    save_file(
        state,
        str(ROOT / "crateprep/roles.safetensors"),
        metadata={"labels": json.dumps(ROLES), "depth": "8"},
    )
    results = dict(
        epoch=choice,
        train=len(train),
        sources=len({r["pmcid"] for r in new}),
        article_counts=dict(collections.Counter(r["split"] for r in new)),
    )
    predictions = {}
    for version, params in [
        ("v17", load_file(str(E / "roles17.safetensors"))),
        ("v18", state),
    ]:
        results[version], predictions[version] = evaluate(params, x, data)
        print(
            version,
            [
                (k, {a: v for a, v in values.items() if a != "roles"})
                for k, values in results[version].items()
            ],
        )
    (A / "comparison.json").write_text(json.dumps(results, indent=2) + "\n")
    (A / "predictions.jsonl").write_text(
        "".join(
            json.dumps(
                dict(
                    sha256=r["sha256"],
                    origin=r["origin"],
                    v17=predictions["v17"][i],
                    v18=predictions["v18"][i],
                )
            )
            + "\n"
            for i, r in enumerate(data)
            if r["split"] == "test"
        )
    )


if __name__ == "__main__":
    run()
