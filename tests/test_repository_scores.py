from research.paths import ROOT
import csv
from collections import Counter
from unittest import TestCase

from cratebench.selective import FIELDS
from research.reports.whole_report import W, read


class ArchivedRuns(TestCase):
    def test_project_identity(self):
        projects = read(W / "projects.json")
        self.assertEqual(len({x["repo"] for x in projects}), 50)
        self.assertEqual(
            Counter(x["group"] for x in projects),
            {"public": 10, "holdout": 30, "research": 10},
        )
        for x in projects:
            self.assertRegex(x["commit"], r"^[a-f0-9]{40}$")
            self.assertRegex(x["tree_sha256"], r"^[a-f0-9]{64}$")
            self.assertTrue(x["url"].endswith(x["commit"]))

    def test_payloads(self):
        for x in read(W / "verified.json"):
            self.assertTrue(x["valid"])
            self.assertNotIn("license", x["prefill"])
            self.assertNotIn("datePublished", x["prefill"])
            self.assertLessEqual(len(x["packet"]), 6)
            links = {(e["source"], e["target"]): e["directions"] for e in x["static"]}
            for p in x["pathways"]:
                for k, mode in [("inputs", "reads"), ("outputs", "writes")]:
                    self.assertTrue(p[k])
                    for target in p[k]:
                        self.assertIn(mode, links[p["script"], target])

    def test_decisions(self):
        evidence = {r["id"]: r for r in read(W / "verified.json")}
        for arm in ["balanced", "3b"]:
            decisions = read(W / (arm + ".json"))
            self.assertEqual(len(decisions), 100)
            for x in decisions:
                data = evidence[x["id"]]
                self.assertEqual(x["prompt_hash"], data["prompt_hash"])
                self.assertIn(x["model"], FIELDS[x["field"]])
                self.assertEqual(x["corroborated"] != "unknown", bool(x["citations"]))
                for ref in x["citations"]:
                    self.assertTrue(
                        any(
                            all(e[k] == v for k, v in ref.items())
                            for e in data["packet"]
                        )
                    )

    def test_scores(self):
        with (W / "model-scores.csv").open() as f:
            for x in csv.DictReader(f):
                self.assertEqual(
                    int(x["known"]),
                    sum(int(x[k]) for k in ("correct", "wrong_claims", "missing")),
                )

    def test_pair_reference(self):
        refs = read(ROOT / "cratebench/relations.json")
        with (W / "edge-scores.csv").open() as f:
            actual = {
                (r["project"], r["script"], r["file"]): r["reference"]
                for r in csv.DictReader(f)
            }
        self.assertEqual(
            actual,
            {
                (k, s, t): label
                for k, (s, ts) in refs.items()
                for t, (label, _) in ts.items()
            },
        )
