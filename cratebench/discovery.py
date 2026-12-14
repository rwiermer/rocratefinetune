"""Measure rule-only discovery. Unannotated pairs are counted separately."""

import argparse
import csv
import json
import tempfile
from importlib.resources import files
from pathlib import Path
from urllib.parse import quote

from crateprep.core import database, scan
from crateprep.relations import discover

from .public import acquire, suite, unpack
from .relations import metrics


def run(cache, offline):
    refs = json.loads(files("cratebench").joinpath("relations.json").read_bytes())
    projects = []
    rows = []
    for case in suite():
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "source"
            if (
                unpack(acquire(case, cache, offline), root, case["commit"])
                != case["tree_sha256"]
            ):
                raise ValueError("Mismatched archive")
            state = Path(tmp) / "state"
            scan(root, state)
            with database(state) as db:
                result = discover(db, 2000)
        source, targets = refs[case["id"]]
        doc = "README.rst" if case["id"] == "tardis" else "README.md"
        by_pair = {(p["source"], p["target"]): p["rules"] for p in result["pairs"]}
        checked = 0
        for target, (expected, _) in {**targets, doc: ["N", "control"]}.items():
            if (source, target) in by_pair:
                checked += 1
            rows.append(
                {
                    "project": case["id"],
                    "source": source,
                    "target": target,
                    "expected": expected,
                    "observed": by_pair.get((source, target), "N"),
                }
            )
        projects.append(
            {
                "project": case["id"],
                "commit": case["commit"],
                "sources": result["discovery"],
                "pairs": len(by_pair),
                "unscored": len(by_pair) - checked,
                "review_pairs": [
                    p
                    for p in result["pairs"]
                    if p["source"] != source or p["target"] not in {*targets, doc}
                ],
                "intermediates": [
                    r
                    for r in result["artifacts"]
                    if r["role"] == "intermediate candidate"
                ],
            }
        )
    return {
        "suite": "discovery-v1",
        "annotated_only": metrics(rows, "observed"),
        "projects": projects,
        "cases": rows,
    }


def review_sheet(data, path):
    repos = {c["id"]: c["repo"] for c in suite()}
    with path.open("x", encoding="utf-8", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(
            [
                "project",
                "commit",
                "source",
                "target",
                "source_url",
                "target_url",
                "review_label",
                "evidence_lines",
                "notes",
            ]
        )
        for proj in data["projects"]:
            base = f"https://github.com/{repos[proj['project']]}/blob/{proj['commit']}/"
            for pair in proj["review_pairs"]:
                writer.writerow(
                    [
                        proj["project"],
                        proj["commit"],
                        pair["source"],
                        pair["target"],
                        base + quote(pair["source"]),
                        base + quote(pair["target"]),
                        "",
                        "",
                        "",
                    ]
                )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cache", type=Path, default=Path("public-cache"))
    p.add_argument("--offline", action="store_true")
    p.add_argument("--review-sheet", type=Path)
    args = p.parse_args()
    data = run(args.cache, args.offline)
    if args.review_sheet:
        review_sheet(data, args.review_sheet)
    print(json.dumps(data, indent=2))
