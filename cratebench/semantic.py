import argparse
import hashlib
import json
import tempfile
import time
from importlib.resources import files
from pathlib import Path

from crateprep.core import database, scan
from crateprep.relations import LocalModel
from crateprep.semantic import UNKNOWN, propose

from .public import acquire, suite, unpack


def run(cache, offline, model):
    annotations = json.loads(
        files("cratebench").joinpath("semantics.json").read_bytes()
    )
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
                start = time.perf_counter()
                r = propose(db, model)
                elapsed = time.perf_counter() - start
        row = {
            "project": case["id"],
            "commit": case["commit"],
            "expected": annotations[case["id"]][:2],
            "packet_hash": hashlib.sha256(
                json.dumps(r["packet"], sort_keys=True).encode()
            ).hexdigest(),
            "evidence": [[v["path"], v["location"]] for v in r["packet"]],
            "rules": r["rules"],
            "model": r["model"],
            "seconds": round(elapsed, 3),
            "mentions": len(r["mentions"]),
            "descriptions": sum(bool(v["description"]) for v in r["mentions"]),
        }
        if model:
            row["hybrid"] = [
                v if v != UNKNOWN else w for v, w in zip(r["rules"], r["model"])
            ]
        rows.append(row)
    scores = {}
    for k in ["rules", "model", "hybrid"] if model else ["rules"]:
        scores[k] = {
            field: sum(r[k][i] == r["expected"][i] for r in rows)
            for i, field in enumerate(["domain", "method"])
        }
        scores[k]["abstained"] = sum(r[k].count(UNKNOWN) for r in rows)
    return {
        "suite": "semantic-v1",
        "model_sha256": model.digest if model else None,
        "scores": scores,
        "results": rows,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, default=Path("public-cache"))
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--model", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            run(
                args.cache, args.offline, LocalModel(args.model) if args.model else None
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
