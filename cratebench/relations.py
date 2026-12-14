"""Benchmark selected static relationships separately from root metadata."""

import argparse
import json
import tempfile
import time
from importlib.resources import files
from pathlib import Path

from crateprep.relations import LABELS, LocalModel, classify, kind, parse

from .public import acquire, suite, unpack


def metrics(rows, key):
    tp = fp = fn = exact = 0
    for row in rows:
        expected = set(LABELS[row["expected"]])
        observed = set(LABELS[row[key] or "N"])
        tp += len(expected & observed)
        fp += len(observed - expected)
        fn += len(expected - observed)
        exact += int(expected == observed)
    return {
        "pairs": len(rows),
        "exact": exact,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
    }


def benchmark(cache, offline, model):
    refs = json.loads(files("cratebench").joinpath("relations.json").read_bytes())
    rows = []
    entities = []
    elapsed = 0
    for c in suite():
        source, targets = refs[c["id"]]
        doc = "README.rst" if c["id"] == "tardis" else "README.md"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            if (
                unpack(acquire(c, cache, offline), root, c["commit"])
                != c["tree_sha256"]
            ):
                raise ValueError("Revision mismatch")
            types = {
                source: "notebook" if c["id"] == "SeattleBike" else "code",
                doc: "documentation",
                **dict.fromkeys(targets, "data"),
            }
            for path, expected in types.items():
                if not (root / path).is_file():
                    raise ValueError(path)
                entities.append(
                    {
                        "project": c["id"],
                        "path": path,
                        "expected": expected,
                        "observed": kind(path),
                    }
                )
            parsed = parse(source, (root / source).read_bytes())
            for target, (expected, location) in {
                **targets,
                doc: ["N", "no README access"],
            }.items():
                start = time.perf_counter()
                row = classify(source, target, parsed, model, True)
                elapsed += time.perf_counter() - start
                rows.append(
                    dict(
                        project=c["id"],
                        commit=c["commit"],
                        expected=expected,
                        annotation=location,
                        **row,
                    )
                )
    return report("static-v1", rows, entities, model, elapsed)


def challenge(model):
    cases = json.loads(files("cratebench").joinpath("challenge.json").read_bytes())
    rows = []
    start = time.perf_counter()
    for name, src, content, target, label in cases:
        row = classify(src, target, parse(src, content.encode()), model, True)
        rows.append({"project": name, "expected": label, **row})
    return report("challenge-v1", rows, [], model, time.perf_counter() - start)


def report(name, rows, entities, model, elapsed):
    return {
        "suite": name,
        "model_sha256": model.digest if model else None,
        "runtime": model.version if model else None,
        "classification_seconds": round(elapsed, 3),
        "model_calls": sum(r["model"] is not None for r in rows),
        "entities_correct": sum(r["observed"] == r["expected"] for r in entities),
        "entities_total": len(entities),
        "scores": {
            k: metrics(rows, k)
            for k in (["rules", "model", "hybrid"] if model else ["rules"])
        },
        "pairs": rows,
        "entities": entities,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--cache", type=Path, default=Path("public-cache"))
    parser.add_argument("--offline", action="store_true")
    parser.add_argument(
        "--challenge",
        action="store_true",
        help="12 synthetic ambiguous cases, no downloads",
    )
    args = parser.parse_args()
    model = LocalModel(args.model) if args.model else None
    data = (
        challenge(model)
        if args.challenge
        else benchmark(args.cache, args.offline, model)
    )
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
