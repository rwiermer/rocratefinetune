"""Fit the role head on train only. Select an epoch on development loss."""

import json
import sys

import torch
from safetensors import safe_open
from safetensors.torch import save_file

from crateprep.evidence_adapter import ROLES, head
from research.paths import DATA, RESULTS


def metrics(y, p, labels):
    out = {}
    for label in labels:
        n = y.count(label)
        k = p.count(label)
        tp = sum(a == b == label for a, b in zip(y, p, strict=True))
        out[label] = dict(
            n=n,
            predicted=k,
            tp=tp,
            precision=tp / max(1, k),
            recall=tp / max(1, n),
            f1=2 * tp / max(1, k + n),
        )
    return dict(classes=out, macro_f1=sum(r["f1"] for r in out.values()) / len(labels))


def run(path):
    torch.manual_seed(1717)
    torch.set_num_threads(2)
    rows = [
        json.loads(s)
        for s in (DATA / "evidence/passages.jsonl").read_text().splitlines()
    ]
    pilot = json.loads((RESULTS / "science/labels.json").read_text())
    rows = [r for r in rows if r["split"] != "blind"]
    hashes = [r["sha256"] for r in rows + pilot]
    with safe_open(path, framework="pt") as f:
        if hashes != json.loads(f.metadata()["hashes"]) or len(set(hashes)) != len(
            hashes
        ):
            raise ValueError("vector mismatch")
        x = f.get_tensor("x")
    train, dev, test = [
        [i for i, r in enumerate(rows) if r["split"] == split]
        for split in ("train", "dev", "test")
    ]
    y = torch.tensor([ROLES.index(r["role"]) for r in rows])
    center = x[train].mean(0)
    scale = x[train].std(0).clamp(min=1e-5)
    x = (x - center) / scale
    net = head()
    opt = torch.optim.AdamW(net.parameters(), lr=0.0006)
    loss = torch.nn.CrossEntropyLoss(weight=y[train].bincount().float() ** -0.65)
    best = float("inf")
    for epoch in range(40):
        net.train()
        for i in torch.tensor(train)[torch.randperm(len(train))].split(64):
            opt.zero_grad()
            loss(net(x[i]), y[i]).backward()
            opt.step()
        with torch.no_grad():
            v = loss(net.eval()(x[dev]), y[dev]).item()
            if v < best:
                best = v
                choice = epoch + 1
                state = {k: t.clone() for k, t in net.state_dict().items()}
    save_file(
        dict(**state, center=center, scale=scale),
        str(DATA / "evidence/roles17.safetensors"),
        metadata={"labels": json.dumps(ROLES), "depth": "8"},
    )
    net.load_state_dict(state)
    pred = [ROLES[i] for i in net(x).argmax(1).tolist()]
    prior = json.loads((RESULTS / "science/scores.json").read_text())["scores"]
    truth = [r["finding"] for r in pilot]
    result = dict(
        epoch=choice,
        weak_test=metrics(
            [rows[i]["role"] for i in test], [pred[i] for i in test], ROLES
        ),
        pilot=metrics(
            truth, [s == "finding" for s in pred[len(rows) :]], [True, False]
        ),
        previous=metrics(
            truth, [prior[r["sha256"]] >= 0.5 for r in pilot], [True, False]
        ),
    )
    (DATA / "evidence/results.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)


if __name__ == "__main__":
    run(sys.argv[1])
