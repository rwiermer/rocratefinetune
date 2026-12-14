"""Generate a self-contained offline report."""

from score import scores, output
from records import ROOT
from cratebench.public import suite
import json

if __name__ == "__main__":
    data = scores()
    from coverage_report import slices

    output("domain-slices.csv", slices(data[1]))
    for name, rows in zip(["scores.csv", "decisions.csv", "thresholds.csv"], data):
        output(name, rows)
    docs = {
        x["id"]: [x["title"], x["url"], x["abstract"]]
        for x in map(json.loads, (ROOT / "uci.jsonl").read_text().splitlines())
    }
    docs.update({x["id"]: [x["id"], x["url"], x["doc"]] for x in suite("holdout")})
    txt = (ROOT / "report.html.in").read_text()
    (ROOT / "report.html").write_text(
        txt.replace("PAYLOAD", json.dumps([*data, docs]).replace("<", r"\u003c"))
    )
