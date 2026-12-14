"""Measure UCI transfer separately on trained and newly introduced domain labels."""

from research.corpus.records import load
from research.evaluation.score import output, scores, summarize
from research.paths import DATA


def slices(details):
    known = {
        r["answer"].split("|")[0]
        for r in load(DATA / "previous")
        if r["split"] == "train" and r["task"] == "semantic"
    }
    result = []
    domains = sorted(
        {r["gold"] for r in details if r["suite"] == "uci" and r["field"] == "domain"}
    )
    for arm in sorted({r["arm"] for r in details}):
        for stage in ["rules", "prediction", "hybrid", "selective", "grounded"]:
            for category in ["trained", "new", *domains]:
                cases = [
                    dict(answer=r[stage], gold=r["gold"])
                    for r in details
                    if r["arm"] == arm
                    and r["suite"] == "uci"
                    and r["field"] == "domain"
                    and category
                    in (r["gold"], "trained" if r["gold"] in known else "new")
                ]
                result.append(
                    dict(arm=arm, stage=stage, category=category, **summarize(cases))
                )
    return result


if __name__ == "__main__":
    output("domain-slices.csv", slices(scores()[1]))
