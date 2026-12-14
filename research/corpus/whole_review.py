"""Blind project annotation and consensus scoring, separate from provisional labels."""

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

from research.corpus.adjudicate import compare, read_form
from research.reports.whole_report import W, read, summarize


def form():
    with (W / "blind.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "id",
                "url",
                "title",
                "abstract",
                "reviewer",
                "domain",
                "method",
                "rationale",
            ]
        )
        for r in read(W / "projects.json"):
            writer.writerow(
                [
                    r["id"],
                    r["url"],
                    r["repo"],
                    "Review whole repository at pinned revision",
                    "",
                    "",
                    "",
                    "",
                ]
            )


def score(first, second, out):
    with (W / "blind.csv").open(newline="") as f:
        refs = {x["id"]: x for x in csv.DictReader(f)}
    agreed, conflicts = compare(read_form(first, refs), read_form(second, refs))
    groups = defaultdict(list)
    for arm in ["balanced", "3b"]:
        for x in read(W / (arm + ".json")):
            key = (x["id"], x["field"])
            for stage in ["model", "corroborated"] + (
                ["deployed", "rule"] if arm == "balanced" else []
            ):
                rows = groups[arm, stage, x["field"]]
                if key in agreed:
                    rows.append({"answer": x[stage], "gold": agreed[key]})
    with out.open("x") as stream:
        json.dump(
            {
                "agreed": len(agreed),
                "conflicts": conflicts,
                "metrics": [
                    dict(model=m, stage=s, field=f, **summarize(r))
                    for (m, s, f), r in groups.items()
                ],
            },
            stream,
            indent=2,
        )


if __name__ == "__main__":
    if len(sys.argv) == 1:
        form()
    else:
        score(*map(Path, sys.argv[1:]))
