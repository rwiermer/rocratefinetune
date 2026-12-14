import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cratebench.__main__ import benchmark
from crateprep.core import META, ReviewRequired, database, review, scan, summary
from crateprep.export import build, validate


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.source = base / "project"
        self.state = base / "state"
        self.dest = base / "out"
        self.source.mkdir()
        self.readme = self.source / "README.md"
        self.readme.write_text("# Study\n\nDescription.")
        scan(self.source, self.state)
        self.db = database(self.state)
        self.addCleanup(self.db.close)
        self.answers = ["license=CC0-1.0", "datePublished=2026-03-02"]

    def approve(self):
        review(self.db, self.answers, True)

    def test_invalid_date(self):
        result = review(self.db, ["datePublished=2025-02-29", "license=CC0"], True)
        self.assertIn("datePublished", result["required"])
        with self.assertRaises(ReviewRequired):
            build(self.db, self.dest)

    def test_approval_expires(self):
        self.approve()
        review(self.db, ["description=Changed"], False)
        with self.assertRaises(ReviewRequired):
            build(self.db, self.dest)

    def test_unapproved(self):
        review(self.db, self.answers, False)
        with self.assertRaises(ReviewRequired):
            build(self.db, self.dest)

    def test_stale_content(self):
        self.approve()
        self.readme.write_text("# Study\n\nDescription!")
        with self.assertRaises(ReviewRequired):
            build(self.db, self.dest)
        self.assertFalse(self.dest.exists())

    def test_new_file(self):
        self.approve()
        (self.source / "extra").touch()
        with self.assertRaises(ReviewRequired):
            build(self.db, self.dest)

    def test_symlink(self):
        (self.source / "link").symlink_to(self.state)
        self.assertIn("link", scan(self.source, self.state)["skipped_or_warned"])
        self.approve()
        build(self.db, self.dest)
        self.assertFalse((self.dest / "link").exists())

    def test_rescan(self):
        self.approve()
        scan(self.source, self.state)
        self.assertIn("approval", summary(self.db)["required"])
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM snapshot").fetchone()[0], 2
        )

    def test_corruption(self):
        self.approve()
        build(self.db, self.dest)
        (self.dest / "README.md").write_text("# Study\n\nDescription!")
        self.assertTrue(validate(self.dest))

    def test_duplicate_entity(self):
        self.approve()
        build(self.db, self.dest)
        meta = self.dest / META
        doc = json.loads(meta.read_bytes())
        doc["@graph"].append(doc["@graph"][-1])
        meta.write_text(json.dumps(doc))
        self.assertTrue(validate(self.dest))

    def test_no_overwrite(self):
        self.approve()
        self.dest.mkdir()
        with self.assertRaises(ValueError):
            build(self.db, self.dest)
        with self.assertRaises(ValueError):
            build(self.db, self.source / "out")
        with self.assertRaises(ValueError):
            scan(self.source, self.source / "state")

    def test_benchmark(self):
        report = benchmark(self.dest)
        self.assertEqual((report["passed"], report["total"]), (10, 10))

    def test_cli_status(self):
        for args, expected in [
            (["review", "--state", self.state], 2),
            (["validate", self.source], 3),
            (["inspect", "--state", self.state], 0),
        ]:
            result = subprocess.run(
                [sys.executable, "-m", "crateprep", *args],
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, expected, result.stderr)
            self.assertIsInstance(json.loads(result.stdout), dict)
