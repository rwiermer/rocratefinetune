"""Offline crate-level verification and side-by-side comparison."""

import json
import sys
from collections import defaultdict
from pathlib import Path

from cratebench.learn import save
from crateprep.relations import LABELS
from research.evaluation.score import output, read, summarize
from research.paths import RESULTS, ROOT

W = RESULTS / "whole"


def freeze(folder):
    frozen = []
    for r in read(W / "projects.json"):
        x = read(folder / (r["id"] + ".json"))
        if x["id"] != r["id"] or not x["valid"]:
            raise ValueError(r["repo"])
        for e in x["packet"]:
            e.pop("text")
        frozen.append(x)
    save(W / "verified.json", frozen)


def report():
    projects = {r["id"]: r for r in read(W / "projects.json")}
    records = read(W / "verified.json")
    assert (
        len(records)
        == len(projects)
        == len({r["commit"] for r in projects.values()})
        == 50
    )
    assert {r["id"] for r in records} == set(projects)
    from research.reports.context_report import contextual

    details = contextual(records)
    preds = {}
    for arm in ["balanced", "3b"]:
        rows = read(W / (arm + ".json"))
        preds[arm] = {(r["id"], r["field"]): r for r in rows}
        assert len(rows) == len(preds[arm]) == 100
    refs = read(ROOT / "cratebench/relations.json")
    tests = []
    table = []
    groups = defaultdict(list)
    for x in records:
        assert x["valid"] and x["files"] > 0
        assert x["group"] == projects[x["id"]]["group"]
        assert x["discovery"]["remaining"] == 0
        k = x["id"]
        p = projects[k]
        row = {
            "project": k,
            "group": x["group"],
            "repo": p["repo"],
            "url": p["url"],
            "files": x["files"],
            "valid": x["valid"],
            "default_fields": len(x["baseline"]),
            "prefilled": len(x["prefill"]),
            "name": x["facts"].get("name"),
            "description": x["facts"].get("description"),
            "links": len(x["static"]),
            "pathways": len(x["pathways"]),
            "sources": x["discovery"]["examined"],
        }
        row.update(details[k])
        for f, rule in zip(["domain", "method"], x["rules"], strict=True):
            row[f + "_reference"] = p[f]
            groups["rules", "alone", f].append({"answer": rule, "gold": p[f]})
            for arm, values in preds.items():
                pr = values[k, f]
                assert pr["prompt_hash"] == x["prompt_hash"] and pr["rule"] == rule
                for st in ["model", "corroborated"] + (
                    ["deployed"] if arm == "balanced" else []
                ):
                    groups[arm, st, f].append({"answer": pr[st], "gold": p[f]})
                    row[arm + "_" + st + "_" + f] = pr[st]
        assert [
            row["balanced_deployed_" + f]
            for f in ("domain", "method")
            if row["balanced_deployed_" + f] != "unknown"
        ] == x["keywords"]
        table.append(row)
        if k in refs:
            src, targets = refs[k]
            found = {(e["source"], e["target"]): e["directions"] for e in x["static"]}
            for target, (label, loc) in targets.items():
                answer = next(
                    a for a, d in LABELS.items() if d == found.get((src, target), [])
                )
                tests.append(
                    {
                        "project": k,
                        "script": src,
                        "file": target,
                        "reference": label,
                        "location": loc,
                        "prediction": answer,
                        "correct": answer == label,
                    }
                )
    metrics = [
        dict(arm=a, stage=b, field=c, **summarize(rows))
        for (a, b, c), rows in groups.items()
    ]
    for path, rows in [
        ("crate-scores", table),
        ("model-scores", metrics),
        ("edge-scores", tests),
    ]:
        output("whole/" + path + ".csv", rows)
    payload = json.dumps([table, records, metrics, tests], ensure_ascii=False).replace(
        "<", r"\u003c"
    )
    (W / "report.html").write_text(
        (W / "template.html").read_text().replace("PAYLOAD", payload)
    )
    print(
        sum(x["files"] for x in table),
        "files;",
        sum(x["prefilled"] for x in table),
        "fields;",
        sum(t["correct"] for t in tests),
        "of",
        len(tests),
        "pairs",
    )


if __name__ == "__main__":
    if len(sys.argv) > 1:
        freeze(Path(sys.argv[1]))
    report()
