import unittest
from cratebench.constraints import restrict, labels
from cratebench.learn import allowed


class Tokenizer:
    eos_token_id = 0

    def encode(self, s, **kw):
        return list(map(ord, s))

    def decode(self, ids, **kw):
        return "".join(map(chr, ids))


class Row(list):
    def __getitem__(self, key):
        return Row(super().__getitem__(key))

    def tolist(self):
        return list(self)


class Constraints(unittest.TestCase):
    def test_exact_language(self):
        for task in ("semantic", "flow"):
            options = restrict(Tokenizer(), task, 3, 100)
            paths = [""]
            found = set()
            while paths:
                s = paths.pop()
                for token in options(0, Row([0, 5, 0] + list(map(ord, s)))):
                    if token == 0:
                        self.assertTrue(allowed(task, s))
                        found.add(s)
                    else:
                        paths.append(s + chr(token))
            self.assertEqual(found, set(labels(task)))
            self.assertIn("unknown|unknown" if task == "semantic" else "none", found)

    def test_finished_rows(self):
        self.assertEqual(restrict(Tokenizer(), "flow", 2)(1, Row([0, 0, 0])), [0])

    def test_reject_incomplete_language(self):
        with self.assertRaises(ValueError):
            restrict(Tokenizer(), "semantic", 2, budget=2)
        with self.assertRaises(ValueError):
            labels("other")

    def test_reject_lossy_tokenizer(self):
        tok = Tokenizer()
        tok.decode = lambda *args, **kw: "unknown"
        with self.assertRaises(ValueError):
            restrict(tok, "flow", 1)
