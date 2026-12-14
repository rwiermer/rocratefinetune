import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from crateprep.science import extract, review
from crateprep.web import Studio, read


class ScienceTests(TestCase):
    def run_scan(self, docs, model=None):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for path, text in docs.items():
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text)
            return extract(root, {p: p for p in docs}, model)

    def test_reference_and_code_fence(self):
        fence = chr(96) * 3
        text = (
            "We observed a higher rate in Figure \\@ref(fig:panel).\n"
            + fence
            + "{r panel}\nknitr::include_graphics(here('fig','summary.png'))\n# we observed a different result\n"
            + fence
        )
        r = self.run_scan({"paper/study.Rmd": text, "fig/summary.png": "example"})
        self.assertEqual(len(r["claims"]), 1)
        self.assertEqual(r["claims"][0]["links"][0]["path"], "fig/summary.png")
        self.assertEqual(r["claims"][0]["links"][0]["definition_line"], 2)

    def test_generated_and_missing(self):
        text = "We found a peak in Figure 2 and Figure 3 (results/no.csv).\n## Figure 2"
        r = self.run_scan({"README.md": text})
        self.assertEqual(
            {x["status"] for x in r["claims"][0]["links"]},
            {"definition", "unresolved", "missing"},
        )

    def test_test_links(self):
        r = self.run_scan(
            {
                "article.md": "We found a mean of 17 in results/n.txt.",
                "results/n.txt": "17",
                "test_main.py": "def test_mean():\n    assert int(Path('results/n.txt').read_text()) == 17\n",
                "test_other.py": "assert 1 == 1",
            }
        )
        a = r["claims"][0]["assertions"]
        self.assertEqual(len(a), 1)
        self.assertEqual(a[0]["shared_literals"], ["17"])

    def test_method(self):
        r = self.run_scan(
            {
                "paper.md": "The readings were filtered before calculating the means.\nWe used random sampling with seed 45."
            }
        )
        self.assertEqual(len(r["methods"]), 1)
        self.assertEqual(r["methods"][0]["line"], 1)

    def test_model_cannot_remove_passages(self):
        with patch("crateprep.claim_model.classify", return_value=[0.02]):
            r = self.run_scan(
                {"paper.md": "## Results\nThe system achieved stable convergence."},
                object(),
            )
        self.assertEqual(r["claims"][0]["model_preference"], 0.02)

    def test_review_is_separate(self):
        r = self.run_scan({"README.md": "We found a higher mean in winter."})
        key = r["claims"][0]["id"]
        with self.assertRaises(ValueError):
            review(r, {key: {"output": "outside.csv"}}, set())
        with self.assertRaises(ValueError):
            review(r, {key: {"quote": "changed"}}, set())
        self.assertNotIn("review", r)

    def test_studio(self):
        with tempfile.TemporaryDirectory() as td:
            app = Studio(Path(td))
            job = app.start("sample", "demo")
            app.pool.shutdown()
            folder = app.folder(job["id"])
            data = read(folder / "extraction.json")
            key = data["science"]["claims"][0]["id"]
            d = read(folder / "draft.json")
            d["claim_review"] = {
                key: {
                    "status": "finding",
                    "note": "checked",
                    "output": "results/means.csv",
                }
            }
            d["fields"].update(license="CC0-1.0", datePublished="2026-03-08")
            app.submit(job["id"], d, True)
            self.assertEqual(
                read(folder / "assessment.json")["science"]["review"], d["claim_review"]
            )
            self.assertEqual(read(folder / "extraction.json"), data)

    def test_pdf_opt_in(self):
        r = self.run_scan({"paper.pdf": "placeholder"})
        self.assertIn("--pdf", r["warnings"][0])

    def test_scientific_audit(self):
        from research.evaluation.benchmark16 import S, read

        rows = read(S / "labels.json")
        self.assertEqual(len({x["sha256"] for x in rows}), 52)
        self.assertEqual(
            set(read(S / "scores.json")["scores"]), {x["sha256"] for x in rows}
        )
