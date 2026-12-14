import json
import tempfile
import unittest
from pathlib import Path

from cratebench.relations import challenge, metrics
from crateprep.core import database, scan
from crateprep.relations import analyze, classify, parse


class StaticTests(unittest.TestCase):
    def check(self, code, src="x.py", target="d.csv", model=None):
        return classify(src, target, parse(src, code.encode()), model)

    def test_inplace(self):
        r = self.check("open('d.csv')\nopen('d.csv','w')")
        self.assertEqual(r["rules"], "B")
        self.assertEqual(r["rule_evidence"], {"reads": ["L1"], "writes": ["L2"]})

    def test_unknown_mode(self):
        self.assertEqual(self.check("open('d.csv',mode=mode)")["rules"], "N")

    def test_r(self):
        self.assertEqual(
            self.check('write.table(data, file="d.csv")', "a.R")["rules"], "W"
        )

    def test_notebook(self):
        r = self.check(
            json.dumps(
                {
                    "cells": [
                        {"cell_type": "markdown", "source": ["open('d.csv','w')"]},
                        {
                            "cell_type": "code",
                            "source": ["open('d.csv')"],
                            "outputs": ["write_csv('d.csv')"],
                        },
                    ]
                }
            ),
            "a.ipynb",
        )
        self.assertEqual(r["rule_evidence"], {"reads": ["cell2:L1"]})

    def test_only_comments(self):
        self.assertEqual(self.check("# open('d.csv')")["packet_lines"], [])

    def test_invalid_model(self):
        with self.assertRaises(ValueError):
            self.check("read_custom('d.csv')", model=lambda *_: "new predicate")

    def test_no_override(self):
        r = self.check(
            "open('d.csv')", model=lambda *_: self.fail("unnecessary inference")
        )
        self.assertEqual(r["hybrid"], "R")

    def test_guard(self):
        for text in ["print('d.csv')", "pd.read_csv('old/d.csv')"]:
            r = self.check(
                text, target="new/d.csv", model=lambda *_: self.fail("unsafe proposal")
            )
            self.assertEqual(r["origin"], "unresolved")

    def test_fallback(self):
        r = self.check("file = 'd.csv'\nread_custom(file)", model=lambda *_: "R")
        self.assertEqual(r["origin"], "model")
        self.assertEqual(r["proposed_edges"], ["reads"])

    def test_metrics(self):
        scores = metrics(
            [{"expected": "B", "x": "W"}, {"expected": "N", "x": "W"}], "x"
        )
        self.assertEqual((scores["tp"], scores["fp"], scores["fn"]), (1, 1, 1))

    def test_challenge(self):
        self.assertEqual(challenge(None)["scores"]["rules"]["pairs"], 12)

    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "source"
            root.mkdir()
            (root / "a.py").write_text("open('d.csv')")
            (root / "d.csv").touch()
            state = Path(tmp) / "state"
            scan(root, state)
            with database(state) as db:
                analyze(db, "a.py", ["d.csv"])
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM static_analysis").fetchone()[0], 1
                )
                (root / "a.py").write_text("print(1)")
                with self.assertRaises(ValueError):
                    analyze(db, "a.py", ["d.csv"])
