"""Evaluate one supplied documentation page per project."""

import argparse
import csv
import hashlib
import json
import tempfile
from pathlib import Path

from crateprep.rd import inspect_r
from crateprep.relations import LocalModel
from crateprep.semantic import from_model, from_rules

from .public import acquire, suite, unpack


def verified(case, cache, root, offline):
    if (
        unpack(acquire(case, cache, offline), root, case["commit"])
        != case["tree_sha256"]
    ):
        raise ValueError("Tree mismatch " + case["repo"])


def references():
    ids = suite("orcids")
    return [dict(c, orcid=ids.get(c["id"])) for c in suite("holdout")]


def evaluate(cache, offline, model=None):
    rows = []
    for c in references():
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            verified(c, cache, root, offline)
            raw = (root / c["doc"]).read_bytes()
            if hashlib.sha256(raw).hexdigest() != c["doc_sha256"]:
                raise ValueError("Document mismatch")
            lines = raw.decode().splitlines()
            for k in ("unit", "variable"):
                if c[k] and c[k] not in lines[c[k + "_line"] - 1]:
                    raise ValueError(c["id"] + " " + k)
            if (
                not (root / c["target"]).is_file()
                or c["author"]
                not in (root / "DESCRIPTION")
                .read_text()
                .splitlines()[c["author_line"] - 1]
            ):
                raise ValueError(c["id"])
            p = inspect_r(root, c["doc"])
            tags = from_rules(p["packet"])
            if model:
                extra = (
                    from_model(model, p["packet"])
                    if isinstance(model, LocalModel)
                    else model(p["packet"])
                )
                tags = [a if a != "unknown" else b for a, b in zip(tags, extra)]
            row = {k: c[k] for k in ("id", "commit", "doc", "target", "url")}
            for key in (
                "package",
                "version",
                "author",
                "orcid",
                "domain",
                "method",
                "variable",
                "unit",
                "target",
            ):
                val = {
                    "domain": tags[0],
                    "method": tags[1],
                    "variable": c["variable"]
                    if c["variable"] in p["variables"]
                    else None,
                    "unit": p["variables"].get(c["variable"], {}).get("unit"),
                    "target": c["target"] if c["target"] in p["links"] else None,
                }.get(key, p.get(key))
                row[key + "_gold"] = c[key]
                row[key + "_prediction"] = val
                row[key + "_hit"] = (
                    None
                    if c[key] in ("unknown", None)
                    else int(str(val).casefold() == c[key].casefold())
                )
            row["links"] = p["links"]
            rows.append(row)
    return rows


def scores(rows):
    return {
        k[:-4]: {
            "hits": sum(r[k] or 0 for r in rows),
            "scored": sum(r[k] is not None for r in rows),
        }
        for k in rows[0]
        if k.endswith("_hit")
    }


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", type=Path)
    a = parser.parse_args()
    model = LocalModel(a.model) if a.model else None
    rows = evaluate(a.cache, a.offline, model)
    a.out.mkdir(exist_ok=True, parents=True)
    write_csv(a.out / "holdout-results.csv", rows)
    write_csv(a.out / "holdout-references.csv", references())
    result = {"model": model.digest if model else "rules", "scores": scores(rows)}
    (a.out / "scores.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)


if __name__ == "__main__":
    main()
