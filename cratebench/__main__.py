"""Small synthetic regression benchmark. Gold data stays outside project trees."""

import argparse
import json
import subprocess
import tempfile
from importlib.resources import files
from pathlib import Path

from crateprep.core import FIELDS, META, ReviewRequired, database, review, scan
from crateprep.export import build, validate


def evaluate(case, base, external=False):
    source = base / "project"
    state = base / "state"
    for path, text in case["files"].items():
        target = source / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode())
    report = scan(source, state, case.get("exclude", []))
    expected = case["expected"]
    actual = report["fields"]
    errors = []
    if actual != expected:
        errors.append("field mismatch")
    if set(report["required"]) != {"approval", *set(FIELDS).difference(expected)}:
        errors.append("review gaps")
    if "conflict" in case and sorted(report["candidates"]["name"]) != sorted(
        case["conflict"]
    ):
        errors.append("lost conflict")
    if "warnings" in case and len(report["skipped_or_warned"]) != case["warnings"]:
        errors.append("parse warnings")
    dest = base / "crate"
    with database(state) as db:
        facts = set(map(tuple, db.execute("SELECT subject,field,value FROM evidence")))
        for hint in case.get("hints", []):
            if tuple(hint) not in facts:
                errors.append("missing software evidence")
        for field, value in expected.items():
            if ("./", field, value) not in facts:
                errors.append("missing root evidence")
        review(db, [], True)
        if len(expected) < 4:
            try:
                build(db, base / "premature")
                errors.append("incomplete build allowed")
            except ReviewRequired:
                pass
        answers = {
            "name": "Reviewed fixture",
            "description": "Synthetic data for testing.",
            "license": "CC0-1.0",
            "datePublished": "2026-01-01",
        }
        review(db, [k + "=" + v for k, v in answers.items() if k not in expected], True)
        build(db, dest)
        build(db, base / "repeat")
    if (dest / META).read_bytes() != (base / "repeat" / META).read_bytes():
        errors.append("unstable serialization")
    errors.extend(validate(dest))
    graph = json.loads((dest / META).read_bytes())["@graph"]
    if {k: graph[1][k] for k in FIELDS} != {**answers, **expected}:
        errors.append("incorrect root")
    if "encoded" in case and case["encoded"] not in [node["@id"] for node in graph]:
        errors.append("URI encoding")
    payload = {
        f.relative_to(dest).as_posix(): f.read_bytes()
        for f in dest.rglob("*")
        if f.is_file() and f.name != META
    }
    if payload != {
        k: v.encode() for k, v in case["files"].items() if k not in case.get("omit", [])
    }:
        errors.append("incorrect payload")
    result = {
        "id": case["id"],
        "expected": expected,
        "observed": actual,
        "errors": errors,
    }
    if external:
        output = base / "validator.json"
        run = subprocess.run(
            [
                "rocrate-validator",
                "validate",
                "--offline",
                "-p",
                "ro-crate-1.2",
                "-f",
                "json",
                "-o",
                str(output),
                str(dest),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=90,
        )
        if not output.exists():
            raise RuntimeError(run.stderr or run.stdout)
        validation = json.loads(output.read_bytes())
        result["validator"] = {
            **validation["meta"],
            "passed": validation["passed"],
            "skipped": validation["skipped_checks"],
        }
        if run.returncode or not validation["passed"]:
            errors.append(validation["issues"] or "validator failed")
    return result


def benchmark(base, external=False):
    cases = json.loads(files("cratebench").joinpath("cases.json").read_bytes())
    rows = [evaluate(c, base / c["id"], external) for c in cases]
    return {
        "suite": "synthetic-v1",
        "passed": sum(not r["errors"] for r in rows),
        "total": len(rows),
        "correct_prefills": sum(
            r["expected"].get(k) == v for r in rows for k, v in r["observed"].items()
        ),
        "proposed": sum(len(r["observed"]) for r in rows),
        "expected_prefills": sum(len(r["expected"]) for r in rows),
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--keep", type=Path, help="new directory for projects, databases and crates"
    )
    parser.add_argument(
        "--external", action="store_true", help="also invoke rocrate-validator offline"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        if args.keep:
            args.keep.mkdir(parents=True)
        report = benchmark((args.keep or Path(tmp)).resolve(), args.external)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    raise SystemExit(int(report["passed"] != report["total"]))


if __name__ == "__main__":
    main()
