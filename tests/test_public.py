import tempfile
import unittest
import zipfile
from pathlib import Path

from cratebench.public import fingerprint, score, suite, unpack


class PublicTests(unittest.TestCase):
    def setUp(self):
        self.case = suite()[0]
        self.row = {
            "repo": self.case["repo"],
            "commit": self.case["commit"],
            "fields": {},
        }

    def test_revision(self):
        self.row["commit"] = "wrong"
        with self.assertRaises(ValueError):
            score([self.case], [self.row])

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            score([self.case], [self.row, self.row])

    def test_normalization(self):
        self.row["fields"] = {"name": " PALMERPENGUINS  ", "description": "a  TEST"}
        self.case["description_hashes"] = [fingerprint("A test")]
        self.assertEqual(score([self.case], [self.row])["correct"], 2)

    def test_html(self):
        self.row["fields"] = {"name": "palmerpenguins <img>"}
        self.assertEqual(
            score([self.case], [self.row])["by_field"]["name"]["mismatch"], 1
        )

    def test_abstain(self):
        self.assertIsNone(score([self.case], [self.row])["precision"])

    def test_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with zipfile.ZipFile(base / "bad.zip", "w") as z:
                z.comment = b"sha"
                z.writestr("code-sha/../escaped", "bad")
            with self.assertRaises(ValueError):
                unpack(base / "bad.zip", base / "tree", "sha")
            self.assertFalse((base / "escaped").exists())

    def test_manifest(self):
        cases = suite()
        self.assertEqual(len({c["commit"] for c in cases}), 10)
        for c in cases:
            self.assertRegex(c["commit"], "^[a-f0-9]{40}$")
            self.assertEqual(
                len(c["description_sources"]), len(c["description_hashes"])
            )
