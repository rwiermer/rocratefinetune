"""Score independently agreed human labels separately from catalogue labels."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path

from cratebench.selective import FIELDS
from research.evaluation.score import scores, summarize
from research.paths import DATA


def read_form(path, reference):
    seen = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            key = r["id"]
            if (
                key in seen
                or key not in reference
                or any(r[k] != reference[key][k] for k in ("title", "url", "abstract"))
            ):
                raise ValueError("Edited or duplicate case " + key)
            if not r["reviewer"].strip() or not r["rationale"].strip():
                raise ValueError("Incomplete review " + key)
            for k in ("domain", "method"):
                if r[k] not in FIELDS[k]:
                    raise ValueError("Invalid " + k + " for " + key)
            seen[key] = r
    if seen.keys() != reference.keys():
        raise ValueError("Missing cases")
    return seen


def compare(first, second):
    conflicts = []
    agreement = {}
    a = {r["reviewer"].casefold().strip() for r in first.values()}
    b = {r["reviewer"].casefold().strip() for r in second.values()}
    if a & b:
        raise ValueError("Overlapping reviewer IDs")
    for key in first:
        for field in ("domain", "method"):
            x, y = first[key][field], second[key][field]
            if x == y:
                agreement[key, field] = x
            else:
                conflicts.append(dict(id=key, field=field, first=x, second=y))
    return agreement, conflicts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("first", "second", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    with (DATA / "review/projects.csv").open(newline="") as f:
        ref = {r["id"]: r for r in csv.DictReader(f)}
    agreed, conflicts = compare(read_form(args.first, ref), read_form(args.second, ref))
    groups = defaultdict(list)
    for r in scores()[1]:
        k = (r["id"], r["field"])
        if r["suite"] != "uci" or k not in agreed:
            continue
        for stage in ("rules", "hybrid", "selective", "grounded"):
            groups[r["arm"], r["field"], stage].append(
                dict(answer=r[stage], gold=agreed[k])
            )
    results = [
        dict(arm=k[0], field=k[1], stage=k[2], **summarize(v))
        for k, v in groups.items()
    ]
    args.output.mkdir()
    for name, rows, keys in [
        ("conflicts", conflicts, ["id", "field", "first", "second"]),
        ("review-scores", results, ["arm", "field", "stage", *summarize([])]),
    ]:
        with (args.output / (name + ".csv")).open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(rows)
    print(
        len(agreed), "agreed fields including unknown,", len(conflicts), "disagreements"
    )


if __name__ == "__main__":
    main()
