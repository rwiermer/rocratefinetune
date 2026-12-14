"""Reproduce the preliminary scientific evidence audit from pinned public trees."""

import argparse
import csv
import hashlib
import json
import tempfile
from pathlib import Path

from cratebench.public import acquire, unpack
from crateprep.claim_model import classify
from crateprep.core import walk
from crateprep.science import extract
from research.evaluation.benchmark15 import writecsv
from research.paths import MODELS, RESULTS, ROOT

S = RESULTS / "science"


def read(p):
    return json.loads(p.read_text(encoding="utf8"))


def metrics(rows, key):
    tp, fp, fn, tn = [
        sum(r[key] == pred and r["finding"] == actual for r in rows)
        for pred, actual in [(1, 1), (1, 0), (0, 1), (0, 0)]
    ]
    return dict(
        tp=tp,
        fp=fp,
        fn=fn,
        tn=tn,
        precision=tp / (tp + fp) if tp + fp else None,
        recall=tp / (tp + fn) if tp + fn else None,
    )


def adjudicate(rows, path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        labels = list(csv.DictReader(f))
    by_key = {x["sha256"]: x for x in labels}
    if len(labels) != len(rows) or set(by_key) != {row["sha256"] for row in rows}:
        raise ValueError("Provide exactly one decision for every passage")
    for row in rows:
        rating = by_key[row["sha256"]]
        choice = rating["decision"].strip().lower()
        if choice not in ("finding", "other"):
            raise ValueError("Resolve each decision to finding or other")
        row.update(finding=choice == "finding", reason=rating["reason"])


def run(args):
    rows = read(S / "labels.json")
    with (S / "references.csv").open() as f:
        refs = list(csv.DictReader(f))
    catalog = {
        r["id"]: r
        for r in read(RESULTS / "whole/projects.json")
        + read(RESULTS / "transfer15.json")
    }
    projects = sorted({r["project"] for r in rows + refs})
    texts = {}
    for project in projects:
        r = catalog[project]
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / "source"
            if (
                unpack(
                    acquire(r, args.cache, args.offline),
                    folder,
                    r["commit"],
                    allow_branch=True,
                )
                != r["tree_sha256"]
            ):
                raise ValueError(project)
            data = extract(folder, {v: v for v in walk(folder, (), [])})
            found = {(c["path"], c["line"]): c for c in data["claims"]}
            for row in rows + refs:
                if row["project"] != project:
                    continue
                path = row["path"]
                n = int(row["line"])
                row["source"] = (
                    f"https://github.com/{r['repo']}/blob/{r['commit']}/{path}#L{n}"
                )
                c = found.get((path, n))
                if "finding" in row:
                    text = (folder / path).read_text().splitlines()[n - 1].strip()
                    if hashlib.sha256(text.encode()).hexdigest() != row["sha256"]:
                        raise ValueError(path)
                    row["candidate"] = bool(c)
                    row["wording"] = bool(c and c["signal"] == "wording")
                    texts[row["sha256"]] = text
                else:
                    if (folder / row["target"]).is_file() != (
                        row["expected"] == "attached"
                    ):
                        raise ValueError(row)
                    a = (
                        next(
                            (
                                v
                                for v in c["links"]
                                if v["reference"] == row["reference"]
                            ),
                            {},
                        )
                        if c
                        else {}
                    )
                    row["observed"] = a.get("status", "not retrieved")
                    row["correct"] = (
                        row["observed"] == row["expected"]
                        and (a.get("path") or a.get("requested")) == row["target"]
                    )
    if args.adjudicated:
        adjudicate(rows, args.adjudicated)
    frozen = read(S / "scores.json")
    if (
        hashlib.sha256((ROOT / "crateprep/claim_model.py").read_bytes()).hexdigest()
        != frozen["prompt_code_sha256"]
    ):
        raise ValueError("Changed model prompt")
    if args.base:
        from cratebench.training import AdapterModel

        model = AdapterModel(args.base, MODELS / "balanced", True)
        if model.digest != frozen["model"]:
            raise ValueError("Unexpected adapter")
        scores = classify(model, [texts[r["sha256"]] for r in rows])
    else:
        scores = [frozen["scores"][r["sha256"]] for r in rows]
    for r, s in zip(rows, scores):
        r.update(score=s, model=s >= 0.5, retrieved_model=r["candidate"] and s >= 0.5)
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    if not args.adjudicated:
        writecsv(
            out / "blind-review.csv",
            [
                dict(
                    sha256=r["sha256"],
                    project=r["project"],
                    path=r["path"],
                    line=r["line"],
                    source=r["source"],
                    decision="",
                    reason="",
                )
                for r in sorted(rows, key=lambda x: x["sha256"])
            ],
        )
    writecsv(out / "passages.csv", rows)
    writecsv(out / "links.csv", refs)
    report = dict(
        projects=len(projects),
        passages=len(rows),
        findings=sum(r["finding"] for r in rows),
        labels="imported reviewer decisions"
        if args.adjudicated
        else "provisional assistant annotations",
        reference_matches=sum(x["correct"] for x in refs),
        references=len(refs),
        model_mode="live" if args.base else "recorded",
        **{
            k: metrics(rows, k)
            for k in ("candidate", "wording", "model", "retrieved_model")
        },
    )
    (out / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("cache", type=Path)
    a.add_argument("out", type=Path)
    a.add_argument("--offline", action="store_true")
    a.add_argument("--base", type=Path)
    a.add_argument("--adjudicated", type=Path)
    run(a.parse_args())
