from research.paths import DATA, RESULTS
from unittest import TestCase
from research.corpus.records import rows, load
from research.corpus.sampling import partition, stratify, Stop
from research.evaluation.score import read
from cratebench.learn import digest
from crateprep.relations import relation_prompt
from crateprep.semantic import semantic_prompt
import random, json, csv


class Balanced(TestCase):
    def test_partition(self):
        pool, dev = partition(rows())
        val = [x for x in rows() if x["split"] == "validation"]
        for left, right in [(pool, dev), (pool, val), (dev, val)]:
            self.assertFalse(
                {x["project"] for x in left} & {x["project"] for x in right}
            )
        self.assertEqual(len(pool) + len(dev), 3285)

    def test_quotas(self):
        pool, _ = partition(rows())
        old = {r["id"] for r in load(DATA / "previous")}
        s = stratify(pool, old, random.Random(42))
        for i in range(0, len(s), 32):
            batch = s[i : i + 32]
            self.assertEqual(sum(r["task"] == "flow" for r in batch), 6)
            self.assertEqual(
                sum(r["id"] in old and r["task"] == "semantic" for r in batch), 7
            )

    def test_stop(self):
        stop = Stop()
        self.assertFalse(stop.update(0, 2, []))
        self.assertFalse(stop.update(1, 1, []))
        self.assertTrue(stop.update(2, 1, []))
        self.assertEqual(stop.epoch, 1)
        with self.assertRaises(ValueError):
            stop.update(3, float("nan"), [])

    def test_negatives(self):
        path = RESULTS / "pilot"
        rows1 = list(
            map(json.loads, (path / "negative.jsonl").read_text().splitlines())
        )
        pred = read(path / "negative-predictions.json")
        self.assertEqual(len(rows1), 12)
        for x, y in zip(rows1, pred, strict=True):
            self.assertEqual(
                digest(relation_prompt(x["target"], x["snippets"])), y["prompt_hash"]
            )
            self.assertEqual(y["gold"], "none")

    def test_contexts(self):
        p = RESULTS / "pilot"
        refs = {x["project"]: x for x in read(p / "projects.json")}
        self.assertFalse(set(refs) & {x["project"] for x in rows()})
        with (p / "contexts.csv").open() as f:
            tests = list(csv.DictReader(f))
        self.assertEqual(
            len(set((r["project"], r["field"], r["context"]) for r in tests)), 36
        )
        for r in tests:
            x = refs[r["project"]]
            self.assertEqual(x[r["field"]], r["reference"])
            evidence = x["evidence"]
            packet = {
                "heading": evidence[:1],
                "readme": [z for z in evidence if z["path"] == "README.md"],
                "code": evidence,
            }[r["context"]]
            self.assertEqual(digest(semantic_prompt(packet)), r["prompt_hash"])
