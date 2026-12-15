"""Prepare and reconcile blind reviews of 62 pinned public repositories."""

import argparse
import csv
import json
from pathlib import Path

from research.corpus.adjudicate import compare, read_form
from research.paths import RESULTS


def reference():
    cases = {}
    seen = set()
    for path in (RESULTS / "whole/projects.json", RESULTS / "transfer15.json"):
        for row in json.loads(path.read_text()):
            repo = row["repo"]
            if row["id"] in cases or repo.casefold() in seen:
                raise ValueError("Repeated repository or identifier")
            seen.add(repo.casefold())
            cases[row["id"]] = dict(
                id=row["id"], url=f"https://github.com/{repo}/tree/{row['commit']}",
                title=repo, abstract="Inspect study documentation and source at pinned revision",
                reviewer="", domain="", method="", rationale="",
            )
    return cases


def prepare(path):
    cases = reference()
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=next(iter(cases.values())), lineterminator="\n")
        writer.writeheader()
        writer.writerows(cases.values())


def reconcile(first, second):
    refs = reference()
    forms = [read_form(path, refs) for path in (first, second)]
    for form in forms:
        if len({r["reviewer"].strip().casefold() for r in form.values()}) != 1:
            raise ValueError("Use one reviewer identifier per form")
    agreed, conflicts = compare(*forms)
    return dict(
        projects=len(refs),
        labels=[dict(id=k, field=f, gold=v, evidence=[form[k]["rationale"] for form in forms])
                for (k, f), v in agreed.items() if v != "unknown"],
        unsupported=[dict(id=k, field=f) for (k, f), v in agreed.items() if v == "unknown"],
        conflicts=conflicts,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reviews", type=Path, nargs=2)
    args = parser.parse_args()
    if args.reviews:
        result = reconcile(*args.reviews)
        with args.output.open("x") as stream:
            json.dump(result, stream, indent=2)
    else:
        prepare(args.output)
