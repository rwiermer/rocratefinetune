"""Recompute paired results offline and audit calibration and model identity."""

from collections import defaultdict, Counter
import json, csv
from records import ROOT
from cratebench.learn import digest
from cratebench.selective import decide, fit_policy, check, FIELDS


def read(path):
    return json.loads(path.read_text())


def output(name, rows):
    with (ROOT / name).open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def combined(r, pred):
    if not r["eligible"] or r["rules"] not in ("unknown", "none"):
        return r["rules"]
    return pred


def summarize(group):
    known = [r for r in group if r["gold"] != "unknown"]
    proposed = [r for r in known if r["answer"] not in ("unknown", "none")]
    correct = sum(r["gold"] == r["answer"] for r in known)
    right = sum(r["gold"] == r["answer"] for r in proposed)
    return dict(
        known=len(known),
        correct=correct,
        wrong_claims=len(proposed) - right,
        missing=sum(
            r["gold"] != "none" and r["answer"] in ("unknown", "none") for r in known
        ),
        precision=round(right / len(proposed), 4) if proposed else "",
        accuracy=round(correct / len(known), 4) if known else "",
        unscored_claims=sum(
            r["gold"] == "unknown" and r["answer"] != "unknown" for r in group
        ),
        false_access=sum(r["gold"] == "none" and r["answer"] != "none" for r in known),
    )


def scores(arms=("baseline", "control", "expanded", "balanced")):
    evidence = read(ROOT / "grounding.json")
    details = []
    groups = defaultdict(list)
    identities = []
    thresholds = []
    for arm in arms:
        folder = ROOT / arm
        version = read(folder / "run.json")["run_id"]
        policy = read(folder / "policy.json")
        check(policy, version)
        val = read(folder / "validation.json")
        assert fit_policy(val, version) == policy
        test = read(folder / "test.json")
        assert {r["suite"] for r in test} == {"uci", "challenge", "stress", "holdout"}
        ids = {
            (
                r["suite"],
                r["id"],
                r["field"],
                r["prompt_hash"],
                r["gold"],
                r["rules"],
                r["eligible"],
            )
            for r in val + test
        }
        assert len(ids) == len(val) + len(test)
        assert not {r["prompt_hash"] for r in val} & {r["prompt_hash"] for r in test}
        if identities:
            assert ids == identities[0]
        identities.append(ids)
        for field in FIELDS:
            samples = [
                r
                for r in val
                if r["field"] == field
                and r["gold"] != "unknown"
                and r["eligible"]
                and r["rules"] in ("none", "unknown")
            ]
            claims = [
                r
                for r in samples
                if decide(field, r["prediction"], r["confidence"], policy)
                not in ("none", "unknown")
            ]
            thresholds.append(
                dict(
                    model=arm,
                    field=field,
                    cutoff=policy["thresholds"][field],
                    eligible=len(samples),
                    accepted=len(claims),
                    correct=sum(r["prediction"] == r["gold"] for r in claims),
                    eligible_negative=sum(r["gold"] == "none" for r in samples),
                )
            )
        for r in val + test:
            field = r["field"]
            raw = r["prediction"]
            selected = decide(field, raw, r["confidence"], policy)
            values = dict(
                rules=r["rules"],
                model=raw,
                hybrid=combined(r, raw),
                selective=combined(r, selected),
            )
            ref = evidence[r["prompt_hash"]]
            answer = values["selective"]
            citation = ""
            if answer not in ("unknown", "none"):
                if r["rules"] == answer:
                    citation = ref["rules"].get(answer, "")
                else:
                    citation = ref["matches"].get(answer, "")
                if not citation:
                    answer = "none" if field == "access" else "unknown"
            values["grounded"] = answer
            details.append(
                dict(
                    arm=arm,
                    grounded=answer,
                    citation=citation,
                    source=ref["source"],
                    **r,
                    threshold=policy["thresholds"][field],
                    selective=values["selective"],
                    hybrid=values["hybrid"],
                )
            )
            for stage, answer in values.items():
                groups[arm, r["suite"], field, stage].append(dict(r, answer=answer))

    summary = [
        dict(arm=a, suite=b, field=c, stage=d, **summarize(rows))
        for (a, b, c, d), rows in groups.items()
    ]
    return summary, details, thresholds


if __name__ == "__main__":
    for name, rows in zip(["scores.csv", "decisions.csv", "thresholds.csv"], scores()):
        output(name, rows)
