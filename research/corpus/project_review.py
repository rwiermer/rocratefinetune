"""Generate a blind review form, or evaluate two independent returns."""

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

from research.corpus.adjudicate import compare, read_form
from research.evaluation.score import summarize
from research.paths import RESULTS

P = RESULTS / "pilot"


def form():
    with (P / "blind.csv").open("w", newline="") as f:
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
        for r in json.loads((P / "projects.json").read_text()):
            writer.writerow(
                [
                    r["project"],
                    "https://github.com/" + r["project"] + "/tree/" + r["revision"],
                    r["evidence"][0]["text"],
                    "Inspect the complete pinned repository",
                    "",
                    "",
                    "",
                    "",
                ]
            )


def evaluate(first, second, dest):
    with (P / "blind.csv").open(newline="") as f:
        ref = {r["id"]: r for r in csv.DictReader(f)}
    agreed, conflicts = compare(read_form(first, ref), read_form(second, ref))
    groups = defaultdict(list)
    with (P / "contexts.csv").open(newline="") as f:
        for r in csv.DictReader(f):
            k = (r["project"], r["field"])
            for stage in ["prediction", "rule", "grounded"]:
                group = groups[r["context"], r["field"], stage]
                if k in agreed:
                    group.append(dict(gold=agreed[k], answer=r[stage]))
    with dest.open("x") as out:
        json.dump(
            dict(
                disagreements=conflicts,
                agreed_fields=len(agreed),
                scores=[
                    dict(context=c, field=f, stage=s, **summarize(rows))
                    for (c, f, s), rows in groups.items()
                ],
            ),
            out,
            indent=2,
        )


if __name__ == "__main__":
    if len(sys.argv) == 1:
        form()
    else:
        evaluate(*map(Path, sys.argv[1:]))
