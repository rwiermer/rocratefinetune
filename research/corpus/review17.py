"""Generate a masked review form, reconcile two submissions, or evaluate final labels."""

import argparse
import csv
import json
import random
from pathlib import Path

from crateprep.evidence_adapter import ROLES, predict
from research.paths import DATA, MODELS


def blind():
    rows = [
        json.loads(line)
        for line in (DATA / "evidence/passages.jsonl").read_text().splitlines()
    ]
    result = {r["sha256"]: r for r in rows if r["split"] == "blind"}
    if len(result) != 75 or any("role" in r for r in result.values()):
        raise ValueError("Invalid reserve")
    return result


def sheet(path):
    rows = list(blind().values())
    random.Random(173).shuffle(rows)
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "passage", "source", "role", "reason"])
        for r in rows:
            text = r["text"]
            if text.startswith(("=", "+", "-", "@")):
                text = "'" + text
            writer.writerow([r["sha256"], text, "https://doi.org/" + r["doi"], "", ""])


def read(path):
    data = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if (
                r["id"] in data
                or r["role"] not in (*ROLES, "uncertain")
                or not r["reason"].strip()
            ):
                raise ValueError(
                    "Duplicate ID, invalid role or missing reason on " + r["id"]
                )
            data[r["id"]] = r["role"]
    if data.keys() != blind().keys():
        raise ValueError("Missing or unknown IDs")
    return data


def compare(a, b):
    if a == b:
        raise ValueError("Supply two independent reviews")
    x, y = read(a), read(b)
    diff = [k for k in x if x[k] != y[k]]
    return dict(
        total=len(x),
        agreement=1 - len(diff) / len(x),
        disagreements=diff,
        uncertain=[k for k in x if "uncertain" in (x[k], y[k])],
    )


def score(final, base):
    labels = read(final)
    from cratebench.training import AdapterModel, identity
    from research.training.train17 import metrics

    if identity(base) != json.loads((MODELS / "bases.json").read_text())["large"]:
        raise ValueError("Wrong base")
    data = blind()
    ids = [k for k in labels if labels[k] != "uncertain"]
    if not ids:
        raise ValueError("No scorable passages")
    scores = predict(AdapterModel(base, None, True), [data[k]["text"] for k in ids])
    return dict(
        scored=len(ids),
        excluded=len(data) - len(ids),
        results=metrics(
            [labels[k] for k in ids], [max(s, key=s.get) for s in scores], ROLES
        ),
    )


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    group = a.add_mutually_exclusive_group(required=True)
    group.add_argument("--sheet", type=Path)
    group.add_argument(
        "--compare", nargs=2, type=Path, metavar=("REVIEW_A", "REVIEW_B")
    )
    group.add_argument("--score", nargs=2, type=Path, metavar=("FINAL_CSV", "BASE"))
    p = a.parse_args()
    if p.sheet:
        sheet(p.sheet)
    else:
        print(
            json.dumps(compare(*p.compare) if p.compare else score(*p.score), indent=2)
        )
