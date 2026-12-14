import unittest
from research.corpus.adjudicate import compare
from unittest.mock import patch
from cratebench.training import AdapterModel


class Review(unittest.TestCase):
    def test_difference(self):
        r = dict(reviewer="one", domain="biology", method="unknown")
        agreed, conflicts = compare(
            {"a": r}, {"a": dict(r, reviewer="two", method="survey")}
        )
        self.assertEqual(agreed, {("a", "domain"): "biology"})
        self.assertEqual(len(conflicts), 1)
        with self.assertRaises(ValueError):
            compare({"a": r}, {"a": dict(r, reviewer=" ONE ")})

    def test_adapter_abstain(self):
        class Fake:
            def encode(self, *a, **kw):
                return [1]

            def batch(self, *a, **kw):
                return {
                    "domain": [("astronomy", 0.8)],
                    "method": [("classification", 0.9)],
                }

        with patch(
            "cratebench.training.restore", return_value=(None, Fake(), "version")
        ):
            m = AdapterModel(None, None, True)
            m.policy = {"thresholds": {"domain": 0.7, "method": None}}
            m.decoder = Fake()
            self.assertEqual(
                m.predict_tags([{"text": "example"}]), ["astronomy", "unknown"]
            )
            self.assertEqual(m.decisions[1]["raw"], "classification")
