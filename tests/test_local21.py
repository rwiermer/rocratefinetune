import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from research.corpus.review21 import prepare, reconcile, reference
from research.evaluation.local21 import prompts
from research.reports.local21 import ARMS, evaluate
from research.paths import RESULTS


class PairedLocal(unittest.TestCase):
    def test_prompts(self):
        self.assertEqual(len(prompts()), 188)

    def test_paired_results(self):
        runs = list(evaluate(RESULTS / "local21"))
        self.assertEqual([r["arm"] for r in runs], list(ARMS))
        for run in runs:
            self.assertEqual(run["prompts"], 48)
            self.assertEqual(run["raw"]["known"], 88)
            for key in ("raw", "supported"):
                row = run[key]
                self.assertEqual(row["correct"] + row["missing"] + row["wrong_claims"], 88)

    def test_unpaired(self):
        from research.reports import local21

        def changed(path):
            data = json.loads(path.read_text())
            if path.name == "1.5b.json":
                data["labels"].popitem()
            return data

        with patch.object(local21, "read", changed):
            with self.assertRaisesRegex(ValueError, "Unpaired"):
                list(evaluate(RESULTS / "local21"))

    def test_blind_forms(self):
        with tempfile.TemporaryDirectory() as folder:
            template = Path(folder) / "blank.csv"
            prepare(template)
            self.assertEqual(template.read_bytes(), (RESULTS / "local21/blind.csv").read_bytes())
            with template.open(newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(reference()), 62)
            self.assertTrue(all(not row["domain"] and not row["method"] for row in rows))

            def fill(name, domain):
                path = Path(folder) / name
                with path.open("w", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
                    writer.writeheader()
                    for row in rows:
                        writer.writerow(dict(row, domain=domain, method="unknown",
                                             rationale="README.md line 1", reviewer=name))
                return path

            first = fill("alpha", "ecology")
            second = fill("beta", "biology")
            with self.assertRaisesRegex(ValueError, "Overlapping"):
                reconcile(first, first)
            report = reconcile(first, second)
            self.assertEqual(len(report["unsupported"]), 62)
            self.assertEqual(len(report["conflicts"]), 62)
            self.assertEqual(report["labels"], [])
            third = fill("gamma", "ecology")
            self.assertEqual(len(reconcile(first, third)["labels"]), 62)
