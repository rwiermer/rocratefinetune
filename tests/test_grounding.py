from unittest import TestCase
from crateprep.ground import support, code_support
from crateprep.relations import classify, parse


class Evidence(TestCase):
    def test_offsets(self):
        p = dict(text="We apply regression here", path="README.md", sha256="abc")
        (c,) = support("method", "regression", [p])
        self.assertEqual(p["text"][c["start"] : c["end"]], "regression")
        self.assertEqual(c["sha256"], p["sha256"])

    def test_negation(self):
        self.assertFalse(
            support("method", "regression", [dict(text="No regression was performed")])
        )

    def test_wrong_field(self):
        self.assertFalse(support("domain", "simulation", [dict(text="simulation")]))

    def test_other_file(self):
        raw = b"print('d.csv')\nread_custom('other.csv')"
        r = classify("a.py", "d.csv", parse("a.py", raw), lambda *_: "R", True)
        self.assertEqual(r["model"], "R")
        self.assertEqual(r["hybrid"], "N")

    def test_direction(self):
        self.assertEqual(
            set(code_support("x.R", "d.csv", [("L1", "readRDS('d.csv')")])), {"R"}
        )

    def test_bind(self):
        a = [("L2", "f='d.csv'"), ("L3", "write_custom(f)")]
        self.assertEqual(len(code_support("a.py", "d.csv", a)["W"]), 2)

    def test_cells(self):
        a = [("C1L2", "f='d.csv'"), ("C2L3", "write_custom(f)")]
        self.assertFalse(code_support("a.ipynb", "d.csv", a))

    def test_comment(self):
        self.assertFalse(
            code_support("a.py", "d.csv", [("L1", "# read_custom('d.csv')")])
        )
