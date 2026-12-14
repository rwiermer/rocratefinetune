"""Generate a self-contained offline report."""

import json

from cratebench.public import suite
from research.evaluation.score import output, scores
from research.paths import DATA, RESULTS

if __name__ == "__main__":
    data = scores()
    from research.reports.coverage_report import slices

    output("domain-slices.csv", slices(data[1]))
    for name, rows in zip(["scores.csv", "decisions.csv", "thresholds.csv"], data):
        output(name, rows)
    docs = {
        x["id"]: [x["title"], x["url"], x["abstract"]]
        for x in map(json.loads, (DATA / "uci.jsonl").read_text().splitlines())
    }
    docs.update({x["id"]: [x["id"], x["url"], x["doc"]] for x in suite("holdout")})
    txt = (RESULTS / "report.html.in").read_text()
    (RESULTS / "report.html").write_text(
        txt.replace("PAYLOAD", json.dumps([*data, docs]).replace("<", r"\u003c"))
    )
