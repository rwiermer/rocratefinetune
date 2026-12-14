from research.paths import DATA, RESULTS
import collections, json, unittest
from research.corpus.mine18 import grams, classify, sha


def lines(p):
    return list(map(json.loads, (DATA / p).read_text().splitlines()))


class Articles(unittest.TestCase):
    def setUp(self):
        self.sources = json.loads((DATA / "articles/sources.json").read_bytes())
        self.rows = lines("articles/sentences.jsonl")

    def test_project_split(self):
        old = lines("evidence/passages.jsonl")
        doi = {r["doi"] for r in old}
        self.assertFalse(doi & {a["doi"] for a in self.sources})
        self.assertEqual(len({a["doi"] for a in self.sources}), 69)
        split = {a["pmcid"]: a["split"] for a in self.sources}
        self.assertEqual(
            collections.Counter(split.values()), dict(train=49, dev=10, test=10)
        )
        for r in self.rows:
            self.assertEqual(split[r["pmcid"]], r["split"])
        for a in self.sources:
            self.assertEqual(
                a["license"], "https://creativecommons.org/licenses/by/4.0/"
            )
            self.assertTrue(a["authors"])

    def test_near_duplicates(self):
        seen = set()
        for r in lines("evidence/passages.jsonl"):
            seen.update(grams(r["text"]))
        for r in self.rows:
            new = grams(r["text"])
            self.assertTrue(new and seen.isdisjoint(new))
            self.assertEqual(sha(r["text"]), r["sha256"])
            seen.update(new)

    def test_weak_labels(self):
        self.assertEqual(len(self.rows), 987)
        for r in self.rows:
            self.assertEqual(classify(r["section"], r["text"]), (r["role"], r["cue"]))
            if r["hard_negative"]:
                self.assertIn(r["role"], ("method", "background"))
        self.assertEqual(
            classify("discussion", "Previous studies reported a higher score."),
            ("background", "prior_result"),
        )
        self.assertEqual(
            classify("methods", "We measured the score of 85 participants."),
            ("method", "method_with_result_cues"),
        )

    def test_benchmark(self):
        pred = lines("articles/predictions.jsonl")
        expected = {
            r["sha256"]
            for r in self.rows + lines("evidence/passages.jsonl")
            if r["split"] == "test"
        }
        expected.update(
            r["sha256"] for r in json.loads((RESULTS / "science/labels.json").read_bytes())
        )
        self.assertEqual({r["sha256"] for r in pred}, expected)
        self.assertEqual(len(pred), 320)
        results = json.loads((DATA / "articles/comparison.json").read_bytes())
        for key in ("v17", "v18"):
            candidates = {r["sha256"] for r in pred if r[key] == "finding"}
            hard = {
                r["sha256"]
                for r in self.rows
                if r["split"] == "test" and r["hard_negative"]
            }
            self.assertEqual(
                results[key]["hard_negatives"],
                dict(n=68, false_positives=len(candidates & hard)),
            )
