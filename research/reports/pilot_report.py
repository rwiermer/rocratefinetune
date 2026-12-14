"""Recompute the calibration audit and project pilot from archived decisions."""

import csv
from collections import defaultdict

from cratebench.learn import save
from cratebench.selective import decide, fit_policy
from research.evaluation.score import output, read, summarize
from research.paths import MODELS, RESULTS

P = RESULTS / "pilot"
A = MODELS / "balanced"


def audit():
    extra = read(P / "negative-predictions.json")
    val = read(A / "validation.json")
    version = read(A / "run.json")["run_id"]
    assert all(
        r["field"] == "access"
        and r["gold"] == "none"
        and r["eligible"]
        and r["rules"] == "none"
        for r in extra
    )
    assert len({r["prompt_hash"] for r in extra}) == len(extra)
    assert not {r["prompt_hash"] for r in extra} & {
        r["prompt_hash"] for r in val + read(A / "test.json")
    }
    old = fit_policy(val, version)
    assert old == read(A / "policy.json")
    refit = fit_policy(val + extra, version)
    assert refit == read(A / "policy-pilot.json")
    # Never loosen the acceptance rule solely because more negatives were supplied.
    guarded = fit_policy(val + extra, version)
    limits = [p["thresholds"]["access"] for p in (old, refit)]
    guarded["thresholds"]["access"] = None if None in limits else max(limits)
    save(A / "policy-guarded.json", guarded)
    table = []
    for name, p in [
        ("raw", None),
        ("frozen", old),
        ("refit", refit),
        ("guarded", guarded),
    ]:
        for group, records in [
            (
                "eligible validation",
                [
                    x
                    for x in val
                    if x["field"] == "access" and x["eligible"] and x["rules"] == "none"
                ],
            ),
            ("extra negatives", extra),
        ]:
            answers = [
                dict(
                    gold=r["gold"],
                    answer=decide("access", r["prediction"], r["confidence"], p)
                    if p
                    else r["prediction"],
                )
                for r in records
            ]
            table.append(
                dict(
                    policy=name,
                    subset=group,
                    cutoff=p["thresholds"]["access"] if p else "",
                    **summarize(answers),
                )
            )
    output("pilot/access.csv", table)
    groups = defaultdict(list)
    with (P / "contexts.csv").open() as f:
        for r in csv.DictReader(f):
            for s in ["prediction", "rule", "grounded"]:
                groups[r["context"], r["field"], s].append(
                    dict(answer=r[s], gold=r["reference"])
                )
    output(
        "pilot/summary.csv",
        [
            dict(context=c, field=f, stage=s, **summarize(rows))
            for (c, f, s), rows in groups.items()
        ],
    )


if __name__ == "__main__":
    audit()
