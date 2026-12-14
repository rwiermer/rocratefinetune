import json
import shutil
import tempfile
from pathlib import Path
from unittest import TestCase

from crateprep.core import META
from crateprep.readiness import assess
from crateprep.web import Studio, preview, read


class Readiness(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.crate = home / "crate"
        shutil.copytree(
            Path(__file__).resolve().parents[1] / "examples/recorded-crate", self.crate
        )
        self.run = home / "rerun"
        self.run.mkdir()

    def test_baseline(self):
        r = assess(self.crate)
        self.assertEqual(r["counts"], {"met": 5, "gap": 2, "review": 2})
        self.assertEqual(r["metrics"]["candidate_coverage"], 1)
        self.assertEqual(r["comparison"]["status"], "not_requested")
        self.assertEqual(r["independent_reproduction"], "unverified")

    def test_comparison(self):
        status = lambda: assess(self.crate, self.run)["comparison"]["outputs"][0][
            "status"
        ]
        self.assertEqual(status(), "missing")
        shutil.copytree(self.crate / "results", self.run / "results")
        self.assertEqual(status(), "match")
        (self.run / "results/means.csv").write_text("changed")
        self.assertEqual(status(), "different")

    def test_self_compare(self):
        with self.assertRaises(ValueError):
            assess(self.crate, self.crate)

    def test_tampering(self):
        (self.crate / "analysis.py").write_text("raise RuntimeError()")
        r = assess(self.crate, self.run)
        self.assertEqual(r["comparison"]["status"], "blocked")
        self.assertEqual(
            next(c for c in r["checks"] if c["id"] == "integrity")["status"], "gap"
        )

    def test_invalid_times(self):
        doc = read(self.crate / META)
        action = next(n for n in doc["@graph"] if n["@type"] == "CreateAction")
        action["endTime"] = "2000-01-01T10:00:00+00:00"
        (self.crate / META).write_text(json.dumps(doc))
        r = assess(self.crate, self.run)
        self.assertEqual(r["metrics"]["complete_actions"], 0)
        self.assertEqual(r["comparison"]["status"], "blocked")

    def test_draft_selection(self):
        studio = Studio(self.run)
        key = studio.start("sample", "test")["id"]
        studio.pool.shutdown()
        folder = studio.folder(key)
        d = read(folder / "draft.json")
        r = preview(folder, d)
        self.assertEqual(r["counts"]["pending"], 1)
        self.assertEqual(r["metrics"]["recorded_actions"], 0)
        d["accepted"] = r["available_runs"]
        self.assertEqual(preview(folder, d)["metrics"]["complete_actions"], 1)
        d["fields"].update(license="CC0-1.0", datePublished="2026-03-08")
        studio.submit(key, d, True)
        final = read(folder / "assessment.json")
        self.assertEqual(final["metrics"]["complete_actions"], 1)
        self.assertNotIn("pending", final["counts"])
        self.assertEqual(final["revision"], 1)

    def test_no_execution(self):
        p = self.crate / "analysis.py"
        p.write_text("raise Exception('do not run')")
        self.assertEqual(assess(self.crate)["stage"], "crate")
