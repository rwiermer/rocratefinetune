"""Audit whether the selected lines actually describe or just mention each target."""

import argparse
import json
import tempfile
from importlib.resources import files
from pathlib import Path

from crateprep.core import database, scan
from crateprep.semantic import collect

from .public import acquire, suite, unpack


def run(cache, offline):
    refs = json.loads(files("cratebench").joinpath("docs.json").read_bytes())
    rows = []
    totals = {"mentions": 0, "description_candidates": 0}
    for case in suite():
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "source"
            if (
                unpack(acquire(case, cache, offline), root, case["commit"])
                != case["tree_sha256"]
            ):
                raise ValueError("Revision mismatch")
            state = Path(tmp) / "state"
            scan(root, state)
            with database(state) as db:
                _, links = collect(db)
            totals["mentions"] += len(links)
            totals["description_candidates"] += sum(
                bool(l["description"]) for l in links
            )
            for project, doc, line, target, label in refs:
                if case["id"] != project:
                    continue
                if not (root / target).is_file() or not (root / doc).is_file():
                    raise ValueError(target)
                found = [
                    l
                    for l in links
                    if l["subject"] == doc
                    and l["target"] == target
                    and l["location"].split("-")[0] == f"L{line}"
                ]
                pred = (
                    "absent"
                    if not found
                    else "describes"
                    if any(l["description"] for l in found)
                    else "mentions"
                )
                rows.append(
                    {
                        "project": project,
                        "source": doc,
                        "line": line,
                        "target": target,
                        "expected": label,
                        "observed": pred,
                    }
                )
    if len(rows) != len(refs):
        raise ValueError("Incomplete run")
    return {
        "suite": "documentation-v1",
        "counts": totals,
        "correct": sum(r["expected"] == r["observed"] for r in rows),
        "total": len(rows),
        "cases": rows,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cache", type=Path, default=Path("public-cache"))
    p.add_argument("--offline", action="store_true")
    args = p.parse_args()
    print(json.dumps(run(args.cache, args.offline), indent=2))
