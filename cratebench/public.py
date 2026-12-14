"""Public repository benchmark. Download, verify and scan without executing code."""

import argparse
import hashlib
import json
import stat
import tempfile
import unicodedata
import urllib.request
import zipfile
from importlib.resources import files
from pathlib import Path

from crateprep.core import scan


def suite(name="public"):
    return json.loads(files("cratebench").joinpath(name + ".json").read_bytes())


def normalized(text):
    return " ".join(unicodedata.normalize("NFC", text).split()).casefold()


def fingerprint(text):
    return hashlib.sha256(normalized(text).encode()).hexdigest()


def unpack(archive, root, commit, *, allow_branch=False):
    manifest = []
    with zipfile.ZipFile(archive) as z:
        if (
            z.comment != commit.encode()
            or len(z.infolist()) > 5000
            or sum(i.file_size for i in z.infolist()) > 350_000_000
        ):
            raise ValueError("Unexpected revision or archive limits exceeded")
        for item in z.infolist():
            if item.is_dir():
                continue
            prefix, _, path = item.filename.partition("/")
            if (
                not (
                    prefix.endswith("-" + commit)
                    or (allow_branch and prefix.endswith(("-main", "-master")))
                )
                or "\\" in path
                or ":" in path
                or any(x in (".", "..", "") for x in path.split("/"))
            ):
                raise ValueError("Unsafe member path")
            if stat.S_ISLNK(item.external_attr >> 16):
                continue
            dst = root / path
            dst.parent.mkdir(parents=True, exist_ok=True)
            h = hashlib.sha256()
            with z.open(item) as src, dst.open("xb") as out:
                while block := src.read(1024 * 1024):
                    h.update(block)
                    out.write(block)
            manifest.append([path, h.hexdigest()])
    return hashlib.sha256(
        json.dumps(sorted(manifest), separators=(",", ":")).encode()
    ).hexdigest()


def acquire(case, cache, offline):
    path = cache / (case["commit"] + ".zip")
    if not path.exists():
        if offline:
            raise FileNotFoundError(path)
        cache.mkdir(parents=True, exist_ok=True)
        url = "https://codeload.github.com/" + case["repo"] + "/zip/" + case["commit"]
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            part = Path(tmp) / "source.zip"
            with (
                urllib.request.urlopen(url, timeout=120) as src,
                part.open("wb") as out,
            ):
                while block := src.read(1024 * 1024):
                    if out.tell() + len(block) > 100_000_000:
                        raise ValueError("Download too large")
                    out.write(block)
            part.replace(path)
    return path


def predict(case, cache, base, offline):
    archive = acquire(case, cache, offline)
    root = base / "project"
    if unpack(archive, root, case["commit"]) != case["tree_sha256"]:
        raise ValueError("Content hash mismatch for " + case["repo"])
    report = scan(root, base / "state")
    return {
        "repo": case["repo"],
        "commit": case["commit"],
        "files": report["files"],
        "bytes": report["bytes"],
        "inventory": report["digest"],
        "fields": report["fields"],
    }


def score(cases, rows):
    if len(cases) != len(rows) or {r["repo"] for r in rows} != {
        c["repo"] for c in cases
    }:
        raise ValueError("Incomplete or duplicate predictions")
    counts = {
        k: {"correct": 0, "miss": 0, "mismatch": 0} for k in ("name", "description")
    }
    results = []
    for case in cases:
        row = next(r for r in rows if r["repo"] == case["repo"])
        if row["commit"] != case["commit"]:
            raise ValueError("Revision mismatch")
        fields = row["fields"]
        verdict = {}
        for key, tally in counts.items():
            value = fields.get(key)
            if value is not None and not isinstance(value, str):
                raise ValueError("Expected text or null")
            if not value or not normalized(value):
                status = "miss"
            elif key == "name":
                status = (
                    "correct"
                    if normalized(value) in [normalized(n) for n in case["names"]]
                    else "mismatch"
                )
            else:
                status = (
                    "correct"
                    if fingerprint(value) in case["description_hashes"]
                    else "mismatch"
                )
            verdict[key] = status
            tally[status] += 1
        results.append(
            {
                "repo": case["repo"],
                "commit": case["commit"],
                "verdict": verdict,
                "release_fields_proposed": [
                    k for k in ("license", "datePublished") if fields.get(k)
                ],
            }
        )
    correct = sum(v["correct"] for v in counts.values())
    proposed = correct + sum(v["mismatch"] for v in counts.values())
    return {
        "suite": "public-v1",
        "projects": len(rows),
        "by_field": counts,
        "correct": correct,
        "proposed": proposed,
        "targets": 2 * len(rows),
        "precision": correct / proposed if proposed else None,
        "coverage": correct / (2 * len(rows)),
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("public-cache"))
    parser.add_argument(
        "--offline", action="store_true", help="only use cached archives"
    )
    parser.add_argument(
        "--keep",
        type=Path,
        help="new directory for extracted projects and SQLite evidence",
    )
    parser.add_argument(
        "--predictions", type=Path, help="write raw predictions to a new JSON file"
    )
    parser.add_argument(
        "--score", type=Path, help="score existing JSON predictions without downloading"
    )
    parser.add_argument("--suite", choices=["public", "extra"], default="public")
    args = parser.parse_args()
    cases = suite(args.suite)
    if args.score:
        if args.predictions or args.keep:
            parser.error("--score cannot be combined with --predictions or --keep")
        rows = json.loads(args.score.read_bytes())
    else:
        if args.keep:
            args.keep.mkdir(parents=True)
        rows = []
        for case in cases:
            with tempfile.TemporaryDirectory() as tmp:
                base = (args.keep / case["id"] if args.keep else Path(tmp)).resolve()
                rows.append(predict(case, args.cache, base, args.offline))
        if args.predictions:
            with args.predictions.open("x", encoding="utf8") as out:
                json.dump(rows, out, ensure_ascii=False, indent=2)
    report = score(cases, rows)
    report["suite"] = args.suite + "-v1"
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
