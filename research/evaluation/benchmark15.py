"""Rebuild pinned crates, verify identities and run paired reproducibility challenges."""

import argparse
import csv
import hashlib
import json
import shutil
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from cratebench.learn import digest
from crateprep.core import META, walk
from crateprep.readiness import assess
from research.corpus.crates import W, acquire, read, run
from research.paths import RESULTS, ROOT


def rebuild(item):
    r, cache, home, offline = item
    key = r["id"]
    expected = next(x for x in read(W / "verified.json") if x["id"] == key)
    dest = home / key
    with tempfile.TemporaryDirectory(dir=home) as td:
        tmp = Path(td)
        result = run(
            r, acquire(r, cache, offline), tmp, True, read(W / "registry.json")
        )
        for k in ("crate", "payload", "files", "bytes"):
            if result[k] != expected[k]:
                raise ValueError((key, k, result[k], expected[k]))
        (tmp / "out").rename(dest)
    print(key, flush=True)


def build(cache, home, jobs, offline):
    home.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(jobs) as pool:
        list(
            pool.map(
                rebuild, [(r, cache, home, offline) for r in read(W / "projects.json")]
            )
        )


# The mutations and scoring targets are defined independently of assay responses.
CASES = {
    "payload_deleted": ("integrity", "Remove an inventoried project file"),
    "payload_changed": ("integrity", "Append bytes to an inventoried project file"),
    "license_removed": ("identity", "Remove the required license field"),
    "input_missing": (
        "trace",
        "Remove the local input and its inventory entry, retaining the action reference",
    ),
    "input_omitted": ("trace", "Delete the input link from the recorded action"),
    "wrong_input": ("trace", "Point the action at an unrelated existing file"),
    "wrong_time": ("trace", "Place completion before start"),
    "result_omitted": ("trace", "Delete the output link from the action"),
    "instructions_removed": ("command", "Remove probe run instructions"),
    "command_broken": ("command", "Change the command to a nonexistent script"),
    "environment_removed": ("environment", "Remove runtime and package instructions"),
    "dependency_missing": (
        "environment",
        "Remove the required pandas dependency while retaining the runtime",
    ),
    "criterion_removed": (
        "verification",
        "Remove the expected value and comparison rule",
    ),
    "irrelevant_test": (
        "verification",
        "Replace the criterion with an unrelated passing test",
    ),
    "output_missing": (
        "comparison",
        "Omit the declared output from the comparison directory",
    ),
    "output_changed": ("comparison", "Provide a different numerical result"),
}


def control(case):
    return (
        "original"
        if case in ("payload_deleted", "payload_changed", "license_removed")
        else "probe"
    )


def status(report, target):
    if target == "comparison":
        return report["comparison"]["status"]
    return next(c["status"] for c in report["checks"] if c["id"] == target)


def alarm(state):
    return state in ("gap", "mismatch")


def trial(item):
    r, home, idx = item
    key = r["id"]
    src = home / key
    expected = next(x for x in read(W / "verified.json") if x["id"] == key)
    doc = read(src / META)
    if digest(doc) != expected["crate"]:
        raise ValueError("Descriptor drift: " + key)
    original = assess(src)
    if (
        status(original, "integrity") != "met"
        or original["metrics"]["recorded_actions"]
    ):
        raise ValueError("Baseline mismatch: " + key)
    real = sorted(p for p in walk(src, (), []) if p != META)
    if len(real) != expected["files"]:
        raise ValueError(key)
    victim = max(real, key=lambda p: (src / p).stat().st_size)
    variant = idx
    readme = ["README.md", "REPRODUCE.md", "HOWTO.md"][variant]
    prefix = "benchmark_probe/"
    if (src / "benchmark_probe").exists():
        raise ValueError(key)

    def evaluate(case):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            folder = base / "crate"
            # The source and cache are never modified.
            shutil.copytree(src, folder)
            g = read(folder / META)
            root = next(n for n in g["@graph"] if n["@id"] == "./")
            if case == "payload_deleted":
                (folder / victim).unlink()
            elif case == "payload_changed":
                with (folder / victim).open("ab") as stream:
                    stream.write(b"corruption")
            elif case == "license_removed":
                del root["license"]
            else:

                def ref(path):
                    return {"@id": prefix + path}

                def attach(path, body):
                    f = folder / prefix / path
                    f.parent.mkdir(exist_ok=True, parents=True)
                    data = body.encode()
                    f.write_bytes(data)
                    root["hasPart"].append(ref(path))
                    g["@graph"].append(
                        {
                            **ref(path),
                            "@type": "File",
                            "name": f.name,
                            "sha256": hashlib.sha256(data).hexdigest(),
                            "contentSize": str(len(data)),
                        }
                    )

                if case != "input_missing":
                    attach("in.csv", "x\n2\n4\n")
                attach("unrelated.csv", "x\n9\n")
                attach("results/mean.txt", "3.0\n")
                attach(
                    "mean.py",
                    "import pandas as pd\nfrom pathlib import Path\nx=pd.read_csv('in.csv')['x']\nPath('results/mean.txt').write_text(str(x.mean())+'\\n')\n",
                )
                guide = [
                    "Use an isolated environment. Work inside benchmark_probe. Computation is deterministic."
                ]
                if case != "environment_removed":
                    guide.append("Python 3.11.9")
                    if case != "dependency_missing":
                        guide.append("Install pandas==2.2.3")
                if case != "instructions_removed":
                    guide.append(
                        "python missing.py"
                        if case == "command_broken"
                        else "python mean.py"
                    )
                if case == "irrelevant_test":
                    attach("test_trivial.py", "def test_one(): assert 1 == 1\n")
                elif case != "criterion_removed":
                    guide.append("Expected value of results/mean.txt is exactly 3.0.")
                attach(readme, "\n".join(guide) + "\n")
                action = {
                    "@id": "#record-benchmark",
                    "@type": "CreateAction",
                    "name": "Synthetic probe only",
                    "instrument": ref("mean.py"),
                    "object": ref(
                        "unrelated.csv" if case == "wrong_input" else "in.csv"
                    ),
                    "result": ref("results/mean.txt"),
                    "actionStatus": "http://schema.org/CompletedActionStatus",
                    "startTime": "2025-01-01T10:00:00Z",
                    "endTime": "2025-01-01T10:01:00Z",
                }
                if case == "input_omitted":
                    del action["object"]
                if case == "result_omitted":
                    del action["result"]
                if case == "wrong_time":
                    action["endTime"] = "2024-01-01T10:00:00Z"
                g["@graph"].append(action)
                root.setdefault("mentions", []).append({"@id": action["@id"]})
            (folder / META).write_text(json.dumps(g))
            compare = None
            if case in ("probe", "output_changed", "output_missing"):
                compare = base / "comparison"
                out = compare / prefix / "results/mean.txt"
                out.parent.mkdir(parents=True)
                if case != "output_missing":
                    out.write_bytes(b"4.0\n" if case == "output_changed" else b"3.0\n")
            return assess(folder, compare)

    probe = evaluate("probe")
    if status(probe, "integrity") != "met" or status(probe, "comparison") != "match":
        raise ValueError("Invalid control " + key)
    results = []
    for case, (target, _) in CASES.items():
        if variant and target not in ("command", "environment", "verification"):
            continue
        negative = original if control(case) == "original" else probe
        positive = evaluate(case)
        before = status(negative, target)
        after = status(positive, target)
        results.append(
            dict(
                project=key,
                group=r["group"],
                case=case,
                target=target,
                control=control(case),
                guide=readme if control(case) == "probe" else "",
                before=before,
                after=after,
                fp=int(alarm(before)),
                tp=int(alarm(after)),
                new_alarm=int(alarm(after) and not alarm(before)),
                victim=victim if case.startswith("payload_") else "",
            )
        )
    baseline = dict(
        project=key,
        group=r["group"],
        commit=r["commit"],
        url=r["url"],
        files=len(real),
        descriptor=original["descriptor_sha256"],
        synthetic_fields="|".join(
            k
            for k in ("name", "description", "license", "datePublished")
            if k not in expected["prefill"]
        ),
        **{c["id"]: c["status"] for c in original["checks"]},
        **original["metrics"],
    )
    print("assessed", key, flush=True)
    return baseline, results


def writecsv(file, rows):
    with file.open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def experiment(home, out, jobs):
    cases = read(W / "projects.json")
    with ProcessPoolExecutor(jobs) as pool:
        runs = list(pool.map(trial, [(r, home, i) for i in range(3) for r in cases]))
    baselines = [b for b, _ in runs[: len(cases)]]
    records = [row for _, rows in runs[: len(cases)] for row in rows]
    sensitivity = [row for _, rows in runs[len(cases) :] for row in rows]
    out.mkdir(parents=True, exist_ok=True)
    writecsv(out / "baselines.csv", baselines)
    writecsv(out / "pairs.csv", records)
    writecsv(out / "sensitivity.csv", sensitivity)
    return baselines, records, sensitivity


def ratio(n, d):
    return round(n / d, 6) if d else None


def measure(rows):
    n = len(rows)
    tp = sum(alarm(r["after"]) for r in rows)
    fp = sum(alarm(r["before"]) for r in rows)
    new = sum(alarm(r["after"]) and not alarm(r["before"]) for r in rows)
    return dict(
        pairs=n,
        tp=tp,
        fp=fp,
        fn=n - tp,
        tn=n - fp,
        precision=ratio(tp, tp + fp),
        recall=ratio(tp, n),
        false_alarm_rate=ratio(fp, n),
        new_alerts=new,
        new_rate=ratio(new, n),
        review_after=sum(r["after"] == "review" for r in rows),
    )


def report(out):
    def load(name):
        with (out / (name + ".csv")).open(encoding="utf8") as f:
            return list(csv.DictReader(f))

    base, rows, extra = map(load, ["baselines", "pairs", "sensitivity"])
    ids = {r["id"] for r in read(W / "projects.json")}
    doc = {
        case
        for case, (key, _) in CASES.items()
        if key in ("command", "environment", "verification")
    }
    if {r["project"] for r in base} != ids or len(base) != len(ids):
        raise ValueError("Incomplete baselines")
    for records, cases, guides in (
        (rows, set(CASES), ["README.md"]),
        (extra, doc, ["REPRODUCE.md", "HOWTO.md"]),
    ):
        expected = {
            (p, c, g if control(c) == "probe" else "")
            for p in ids
            for c in cases
            for g in guides
        }
        if (
            len(records) != len(expected)
            or {(r["project"], r["case"], r["guide"]) for r in records} != expected
        ):
            raise ValueError("Missing or duplicated pair")
        for r in records:
            if r["target"] != CASES[r["case"]][0] or r["control"] != control(r["case"]):
                raise ValueError("Invalid pair")
            if (
                int(r["tp"]) != alarm(r["after"])
                or int(r["fp"]) != alarm(r["before"])
                or int(r["new_alarm"]) != (alarm(r["after"]) and not alarm(r["before"]))
            ):
                raise ValueError("Inconsistent alarm flags")
    by_case = [
        dict(
            case=c,
            description=CASES[c][1],
            **measure([r for r in rows if r["case"] == c]),
        )
        for c in CASES
    ]
    by_guide = [
        dict(
            guide=g,
            **measure(
                [r for r in rows + extra if r["case"] in doc and r["guide"] == g]
            ),
        )
        for g in ("README.md", "REPRODUCE.md", "HOWTO.md")
    ]
    summary = dict(
        profile="crateprep-computational/2",
        workflow_checks_sha256=hashlib.sha256(
            (ROOT / "crateprep" / "workflow_checks.py").read_bytes()
        ).hexdigest(),
        evaluator_sha256=hashlib.sha256(
            (ROOT / "crateprep" / "readiness.py").read_bytes()
        ).hexdigest(),
        projects=len(base),
        files=sum(int(r["files"]) for r in base),
        primary=measure(rows),
        by_case=by_case,
        documentation_only=by_guide,
    )
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    writecsv(out / "metrics.csv", by_case)
    template = (RESULTS / "assessment.in.html").read_text(encoding="utf8")
    old = read(RESULTS / "benchmark1/summary.json")
    transfer = read(out / "transfer.json") if (out / "transfer.json").exists() else None
    other = load("transfer") if transfer else []
    data = json.dumps(
        [summary, base, rows, extra, old, transfer, other],
        ensure_ascii=True,
        separators=(",", ":"),
    ).replace("<", "\\u003c")
    (out / "report.html").write_text(
        template.replace("/*DATA*/", data), encoding="utf8"
    )
    print(summary["primary"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument("--jobs", type=int, default=3)
    a = parser.parse_args()
    if not a.report_only:
        if a.out.exists():
            parser.error("Use a new output directory")
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "crates"
            build(a.cache, home, a.jobs, a.offline)
            experiment(home, a.out, a.jobs)
    report(a.out)
