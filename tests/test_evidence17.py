from research.paths import DATA, RESULTS
import csv, hashlib, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from crateprep.evidence_adapter import SUPPORTED
from crateprep.evidence_checks import quantities, relation
from crateprep.science import extract
from research.corpus.structured17 import examples, evaluate
from research.corpus.review17 import blind, read, sheet, compare


class Evidence(unittest.TestCase):
    def test_splits(self):
        rows = [
            json.loads(line)
            for line in (DATA / "evidence/passages.jsonl").read_text().splitlines()
        ]
        for key in ("family", "sha256", "doi"):
            self.assertEqual(len({r[key] for r in rows}), 1213)
        hashes = {
            r["sha256"] for r in json.loads((RESULTS / "science/labels.json").read_text())
        }
        for r in rows:
            self.assertEqual(
                hashlib.sha256(r["text"].encode()).hexdigest(), r["sha256"]
            )
            self.assertNotIn(r["sha256"], hashes)
            self.assertEqual("role" in r, r["split"] != "blind")

    def test_review(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a", Path(d) / "b"
            sheet(a)
            with self.assertRaises(ValueError):
                read(a)
            for path in (a, b):
                with path.open("w") as f:
                    writer = csv.writer(f)
                    writer.writerow(["id", "role", "reason"])
                    for i, k in enumerate(blind()):
                        writer.writerow(
                            [k, "method" if i or path == a else "uncertain", "test"]
                        )
            self.assertEqual(len(compare(a, b)["disagreements"]), 1)

    def test_controls(self):
        self.assertEqual(len(list(examples())), 128)
        for task, x, y in examples():
            self.assertEqual(evaluate(task, x), y)

    def test_offsets(self):
        s = "In 2021, Figure 2 showed −0.2 °C and 1.5e-2 kg."
        self.assertEqual(
            [s[r["start"] : r["end"]] for r in quantities(s)], ["−0.2 °C", "1.5e-2 kg"]
        )

    def test_abstain(self):
        for text in [
            "mean of 2 °C",
            "mean of 2 versus 3",
            "mean of about 2",
            "mean of 2,500",
            "mean of 2–5",
            "not a mean of 2",
        ]:
            self.assertEqual(
                relation(text, 'assert float(Path("a").read_text()) == 2', "a"),
                "insufficient",
            )

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as d:
            files = {
                "paper.md": "We found a mean of 12 in out.txt.\nWe found a smaller gap in Figure 2.",
                "out.txt": "0",
                "test_read.py": 'assert float(Path("out.txt").read_text()) == 11',
                "fig2.png": "",
            }
            for p, s in files.items():
                (Path(d) / p).write_text(s)

            class Engine:
                digest = SUPPORTED[1]

            with (
                patch("crateprep.claim_model.classify", return_value=[0.9, 0.8]),
                patch(
                    "crateprep.evidence_adapter.predict",
                    return_value=[{"method": 0.9}] * 2,
                ),
            ):
                a, b = extract(Path(d), {p: p for p in files}, Engine())["claims"]
            self.assertEqual(a["assertions"][0]["relation"], "contradicts")
            self.assertEqual(a["role"], "method")
            self.assertTrue(a["disagreement"])
            self.assertEqual(a["model_preference"], 0.9)
            self.assertIsNone(b["links"][0]["path"])
            self.assertEqual(b["links"][0]["suggested_path"], "fig2.png")
