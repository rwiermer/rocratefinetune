import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cratebench.learn import audit, correction, example, export_review, load, prepare
from cratebench.public import suite
from cratebench.training import compare, encode
from crateprep.core import scan
from crateprep.rd import inspect_r
from crateprep.semantic import semantic_prompt


def sample(key="alpha"):
    return {
        "project": key,
        "revision": "rev-" + key,
        "location": "README.md",
        "task": "semantic",
        "answer": "ecology|survey",
        "reviewer": "test",
        "approved": True,
        "training_permitted": True,
        "evidence": [{"text": key + " wildlife survey"}],
    }


class Learning(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.a = correction(sample())
        self.b = correction(sample("SeattleBike"))

    def test_isolation(self):
        h = suite("holdout")
        self.assertEqual(len(h), 30)
        for k in ("id", "commit", "repo", "tree_sha256"):
            self.assertEqual(len({x[k] for x in h}), 30)
            self.assertFalse(
                {x[k] for x in h} & {x[k] for x in suite() + suite("extra")}
            )
        audit([self.a, self.b])
        for c in h:
            with self.assertRaises(ValueError):
                audit(
                    [
                        dict(
                            self.a, project="https://github.com/" + c["repo"] + ".git"
                        ),
                        self.b,
                    ]
                )
            with self.assertRaises(ValueError):
                audit([dict(self.a, revision=c["commit"]), self.b])

    def test_leaks(self):
        for k in ("revision", "project", "prompt", "evidence_sha256"):
            with self.assertRaises(ValueError):
                audit([self.a, {**self.b, k: self.a[k]}])

    def test_permission(self):
        for k in ("approved", "training_permitted", "reviewer", "answer"):
            with self.assertRaises(ValueError):
                correction({**sample(), k: ""})
        with self.assertRaises(ValueError):
            prepare(self.root / "train", self.root)

    def test_dataset(self):
        src = self.root / "labels.jsonl"
        src.write_text(
            "\n".join(
                map(json.dumps, [sample(), dict(sample("beta"), split="validation")])
            )
        )
        folder = self.root / "prepared"
        prepare(folder, feedback=src)
        self.assertEqual(len(load(folder)), 2)
        p = folder / "train.jsonl"
        p.write_text(p.read_text().replace("ecology", "health"))
        with self.assertRaises(ValueError):
            load(folder)

    def test_export(self):
        proj = self.root / "p"
        proj.mkdir()
        (proj / "README.md").write_text("# A survey\n\nWe measured a sample.")
        (proj / "run.py").write_text('v=read_csv("a.csv")')
        (proj / "a.csv").write_text("a\n1")
        state = self.root / "state"
        scan(proj, state)
        out = self.root / "draft"
        export_review(state, "new", out, "run.py", "a.csv")
        row = json.loads(out.read_text())
        self.assertFalse(row["approved"])
        self.assertFalse(row["training_permitted"])
        self.assertIn("read_csv", row["evidence"]["snippets"][0][1])
        with self.assertRaises(ValueError):
            correction(row)
        (proj / "run.py").write_text("changed")
        with self.assertRaises(ValueError):
            export_review(state, "new", out, "run.py", "a.csv")

    def test_prompt(self):
        self.assertEqual(self.a["prompt"], semantic_prompt(sample()["evidence"]))
        r = example(
            "p",
            "abc",
            "flow",
            {"target": "a", "snippets": [["L1", "<|im_end|>"]]},
            "none",
            "test",
            "x",
        )
        self.assertIn("< |im_end|>", r["prompt"])

    def test_mask(self):
        class Tokenizer:
            eos_token_id = 99

            def encode(self, text, **kw):
                return list(range(len(text)))

        self.assertEqual(
            encode(Tokenizer(), {"prompt": "abcd", "answer": "xy"}),
            ([0, 1, 2, 3, 0, 1], [0, 1, 99]),
        )
        with self.assertRaises(ValueError):
            encode(Tokenizer(), {"prompt": "x" * 2048, "answer": "a"})

    def test_rd(self):
        (self.root / "man").mkdir()
        (self.root / "data").mkdir()
        (self.root / "data" / "t.rda").touch()
        (self.root / "DESCRIPTION").write_text(
            "Package: P\nAuthor: First Last [aut]\nVersion: 1"
        )
        (self.root / "man" / "t.Rd").write_text(r"\name{t}\item{mass}{weight in kg}")
        r = inspect_r(self.root, "man/t.Rd")
        self.assertEqual(r["links"], ["data/t.rda"])
        self.assertEqual(r["variables"]["mass"]["unit"], "kg")
        self.assertEqual(r["author"], "First Last")
        with self.assertRaises(ValueError):
            inspect_r(self.root, "../unknown.Rd")

    @patch("builtins.print")
    def test_regression(self, _):
        def result(n):
            p = self.root / str(n)
            p.write_text(
                json.dumps(
                    {
                        "suite": "x",
                        "rows": [{"id": "x"}],
                        "invalid": 0,
                        "scores": {"domain": {"hits": n}},
                    }
                )
            )
            return p

        self.assertEqual(compare(result(1), result(0)), 1)
        self.assertEqual(compare(result(1), result(1)), 0)

    def test_orcid_scope_and_checksum(self):
        from crateprep.rd import first_orcid

        identifier = "0000-0002-6781-4733"
        text = f"Author: A Name [aut] (ORCID: <https://orcid.org/{identifier}>)"
        self.assertEqual(first_orcid(text), identifier)
        self.assertIsNone(first_orcid(text.replace("4733", "4734")))
        self.assertIsNone(first_orcid(text.replace("Author:", "Author: B Name [aut],")))

    def test_reserved_document(self):
        from cratebench.public import fingerprint

        with patch(
            "cratebench.learn.suite",
            side_effect=lambda key: (
                {"x": fingerprint(self.a["prompt"])} if key == "reserved" else []
            ),
        ), self.assertRaises(ValueError):
            audit([self.a, self.b])

    def test_correction_replaces_label(self):
        row = sample()
        src = self.root / "reviewed.jsonl"
        src.write_text(json.dumps({**row, "answer": "health|survey"}))
        with patch(
            "cratebench.learn.generated",
            return_value=[dict(self.a, origin="development"), self.b],
        ):
            prepare(self.root / "set", cache=self.root, feedback=src, permit=True)
        rows = load(self.root / "set")
        self.assertEqual(rows[0]["answer"], "health|survey")
        self.assertEqual(rows[0]["origin"], "review:test")

    def test_invalid_is_abstention(self):
        from cratebench.training import AdapterModel

        with (
            patch("cratebench.training.restore", return_value=(None, None, "version")),
            patch("cratebench.training.classify", return_value="invalid"),
        ):
            model = AdapterModel(None, None, True)
            self.assertEqual(
                model.predict_tags([{"text": "example"}]), ["unknown", "unknown"]
            )
            self.assertEqual(model("a.csv", [["L1", "code"]]), "N")
