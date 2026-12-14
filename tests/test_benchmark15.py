import csv
import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from research.evaluation.benchmark15 import CASES, measure
from crateprep.readiness import assess


class ReproBenchmark(unittest.TestCase):
    def test_existing_gap_is_not_new(self):
        m = measure(
            [
                dict(before="gap", after="gap"),
                dict(before="review", after="gap"),
                dict(before="review", after="review"),
            ]
        )
        self.assertEqual(
            (m["tp"], m["fp"], m["new_alerts"], m["review_after"]), (2, 1, 1, 1)
        )
        self.assertIsNone(measure([dict(before="met", after="met")])["precision"])

    def test_pairs(self):
        directory = Path(__file__).resolve().parents[1] / "research/results/benchmark1"
        with (directory / "pairs.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(
            len({(r["project"], r["case"]) for r in rows}), 50 * len(CASES)
        )
        self.assertEqual(
            measure(rows),
            json.loads((directory / "summary.json").read_text())["primary"],
        )
        with (directory / "sensitivity.csv").open() as f:
            extra = list(csv.DictReader(f))
        self.assertEqual(len(extra), 600)
        self.assertEqual(
            measure([r for r in extra if r["guide"] == "HOWTO.md"])["new_alerts"], 0
        )

    def test_version_line_diagnostic(self):
        with TemporaryDirectory() as d:
            folder = Path(d) / "crate"
            shutil.copytree(
                Path(__file__).resolve().parents[1] / "examples/recorded-crate", folder
            )
            (folder / "Makefile").unlink()
            (folder / "README.md").write_text("Python 3.11.9\n")

            def command():
                return next(c for c in assess(folder)["checks"] if c["id"] == "command")

            self.assertEqual(command()["status"], "gap")
            self.assertNotIn("Python 3.11.9", command()["evidence"][0])
            (folder / "README.md").write_text("Runtime version is 3.11.9\n")
            self.assertEqual(command()["status"], "gap")
