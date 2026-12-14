from research.paths import DATA
import tempfile, unittest, json
from pathlib import Path
from research.corpus.assemble import assemble as rebuild
from cratebench.selective import choose_threshold, decide, check, fit_policy, FIELDS
from cratebench.learn import digest, load, audit
from crateprep.semantic import semantic_prompt
from research.evaluation.score import combined, summarize


class Selective(unittest.TestCase):
    def test_ties(self):
        self.assertIsNone(choose_threshold([(0.8, True)] * 10 + [(0.8, False)] * 2))
        self.assertEqual(
            choose_threshold([(0.8, True)] * 9 + [(0.7, False), (0.6, False)]), 0.7
        )

    def test_no_small_sample(self):
        self.assertIsNone(choose_threshold([(0.9, True)] * 9))

    def test_independent(self):
        with self.assertRaises(ValueError):
            fit_policy([dict(suite="uci")], "a")

    def test_filter(self):
        p = dict(
            thresholds=dict(domain=0.5, method=None, access=0.9),
            model="a",
            language=digest(FIELDS),
        )
        check(p, "a")
        self.assertEqual(decide("method", "survey", 1, p), "unknown")
        self.assertEqual(decide("domain", "health", 0.5, p), "health")
        self.assertEqual(decide("access", "both", 0.89, p), "none")
        with self.assertRaises(ValueError):
            check(p, "b")
        with self.assertRaises(ValueError):
            decide("domain", "health", float("nan"), p)

    def test_rules(self):
        self.assertEqual(
            combined(dict(eligible=True, rules="transport"), "health"), "transport"
        )
        self.assertEqual(combined(dict(eligible=False, rules="none"), "both"), "none")

    def test_unknown_unscored(self):
        r = summarize(
            [
                dict(gold="unknown", answer="survey"),
                dict(gold="simulation", answer="unknown"),
            ]
        )
        self.assertEqual(
            (r["known"], r["unscored_claims"], r["missing"], r["wrong_claims"]),
            (1, 1, 1, 0),
        )

    def test_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "set"
            rebuild(out)
            self.assertEqual(load(out), load(DATA / "dataset"))

    def test_reserved(self):
        cases = load(DATA / "dataset")
        u = json.loads((DATA / "uci.jsonl").read_text().splitlines()[0])
        cases[0]["prompt"] = semantic_prompt(
            [{"text": u[k]} for k in ("title", "abstract")]
        )
        with self.assertRaisesRegex(ValueError, "Reserved or duplicate"):
            audit(cases)
