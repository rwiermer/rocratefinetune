from pathlib import Path
import tempfile, unittest, subprocess, json, sys
from crateprep.trace import chain, producers, enrich
from crateprep.science import extract, review
from crateprep.claim_values import compare
from crateprep.web import Studio, preview, read

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples/verification/crate"


class TraceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def files(self, docs):
        for name, body in docs.items():
            f = self.root / name
            f.parent.mkdir(exist_ok=True, parents=True)
            f.write_text(body)
        return {p: p for p in docs}

    def scan(self, docs, records=(), choice=None):
        files = self.files(docs)
        science = extract(self.root, files)
        if choice:
            science = review(
                science, {science["claims"][0]["id"]: {"output": choice}}, set(files)
            )
        return enrich(
            science,
            self.root,
            files,
            records,
            dict(checks=[], comparison=dict(outputs=[])),
        )["claims"][0]["trace"]

    def cli(self, *extra):
        p = subprocess.run(
            [
                sys.executable,
                "-m",
                "crateprep",
                "assess",
                str(DEMO),
                "--science-only",
                *extra,
            ],
            capture_output=True,
            text=True,
        )
        return p.returncode, json.loads(p.stdout)

    def test_demo(self):
        code, report = self.cli()
        self.assertEqual(code, 0)
        first, bad, missing = [r["trace"] for r in report["claims"]]
        self.assertEqual(
            [s["script"] for s in first["steps"]], ["clean.py", "summarize.py"]
        )
        self.assertEqual(first["inputs"], ["data/raw.csv"])
        self.assertEqual(first["values"]["status"], "match")
        self.assertEqual(bad["values"]["status"], "contradiction")
        self.assertEqual(bad["values"]["cells"][0]["recalculation"]["mean"], "12")
        self.assertEqual(missing["status"], "unresolved")
        self.assertEqual(self.cli("--fail-on-contradiction")[0], 3)

    def test_compare(self):
        code, report = self.cli("--compare", str(ROOT / "examples/verification/rerun"))
        self.assertEqual(code, 3)
        a = report["claims"][0]["trace"]
        self.assertEqual(a["values"]["cells"][0]["row"], 2)
        self.assertEqual(a["rerun"]["values"]["cells"][0]["row"], 3)
        self.assertEqual(a["rerun"]["values"]["status"], "contradiction")
        self.assertEqual(
            report, json.loads((ROOT / "examples/verification/example.json").read_text())
        )

    def test_inferred(self):
        docs = {
            "paper.md": "We found a mean of 17 in results/n.txt.",
            "results/n.txt": "17",
            "raw.csv": "x",
            "a.py": "input_data=open('raw.csv')\nopen('results/n.txt','w')\nraise Exception('not executed')",
        }
        t = self.scan(docs)
        self.assertEqual(t["status"], "inferred")
        self.assertEqual(t["steps"][0]["write"], "L2")
        self.assertEqual(t["values"]["status"], "match")
        docs["b.py"] = docs["a.py"]
        t = self.scan(docs)
        self.assertIn("Ambiguous producers", t["issues"][0])

    def test_cycle(self):
        docs = {
            "paper.md": "We found a mean of 17 in y.txt.",
            "x.txt": "1",
            "y.txt": "17",
            "s.py": "open('x.txt')\nopen('y.txt','w')",
            "t.py": "open('y.txt')\nopen('x.txt','w')",
        }
        t = self.scan(docs)
        self.assertEqual(t["status"], "incomplete")
        self.assertIn("Cycle", t["issues"][0])

    def test_time_and_missing(self):
        graph = read(DEMO / "ro-crate-metadata.json")["@graph"]
        paths = {n["@id"]: n["@id"] for n in graph if n["@type"] == "File"}
        graph[-2]["endTime"] = "2030-01-01T10:00:00+00:00"
        t = chain("results/means.csv", producers(DEMO, paths, graph, []))
        self.assertIn("Upstream completion", t["issues"][0])
        paths.pop("data/raw.csv")
        t = chain("results/means.csv", producers(DEMO, paths, graph, []))
        self.assertTrue(any("Missing object" in issue for issue in t["issues"]))

    def test_human_choice(self):
        docs = {"paper.md": "We found a mean of 17.", "x.txt": "22"}
        self.assertEqual(self.scan(docs)["status"], "unresolved")
        t = self.scan(docs, choice="x.txt")
        self.assertEqual(t["selection"], "reviewer")
        self.assertEqual(t["values"]["status"], "contradiction")
        with self.assertRaises(ValueError):
            self.scan(docs, choice="../outside.txt")

    def test_mean(self):
        docs = {
            "paper.md": "We found mean for station B was 12 °C in out.csv.",
            "raw.csv": "station,celsius\nB,11\nB,15",
            "compute.py": "open('raw.csv')\nopen('out.csv','w')",
            "out.csv": "station,mean\nB,12",
        }
        t = self.scan(docs)
        self.assertEqual(t["values"]["status"], "numeric_match")
        calc = t["values"]["cells"][0]["recalculation"]
        self.assertEqual((calc["status"], calc["mean"]), ("different", "13"))

    def test_units_and_duplicates(self):
        claim = dict(
            quote="We found mean for station B was 12 °C in out.csv.", links=[]
        )
        for body in [
            "station,mean [°F]\nB,12",
            "station,mean\nB,12\nB,11",
            "station,mean,mean\nB,12,12",
            "station,mean\nA,12",
            "station,mean\nB,NaN",
            "station,mean\nB,1e9999",
            "station,mean\nB,12,12",
        ]:
            with self.subTest(body=body):
                self.files({"out.csv": body})
                self.assertEqual(
                    compare(self.root, "out.csv", claim)["status"], "unchecked"
                )

    def test_abstain(self):
        self.files({"f.txt": "-2.5e-2"})
        for text in [
            "We found a mean of about 3.",
            "Mean was 3 or 5.",
            "We found no mean of 2.",
            "We found a mean of 3 ± 2.",
            "We found accuracy > 0.9.",
            "We found a mean of 8,000.",
        ]:
            self.assertEqual(
                compare(self.root, "f.txt", dict(quote=text, links=[]))["status"],
                "unchecked",
            )
        self.assertEqual(
            compare(
                self.root, "f.txt", dict(quote="We found a mean of −0.025.", links=[])
            )["status"],
            "match",
        )

    def test_tsv_and_group_order(self):
        claim = dict(
            quote="We found that station A had a higher annual mean than station B (11 °C versus 12 °C, values.tsv).",
            links=[],
        )
        self.files({"values.tsv": "station\tmean [°C]\nB\t12\nA\t11"})
        t = compare(self.root, "values.tsv", claim)
        self.assertTrue(t["order_conflict"])
        self.assertEqual(t["status"], "contradiction")
        self.assertEqual([x["row"] for x in t["cells"]], [3, 2])

    def test_tampered_mean_and_multiple_citations(self):
        docs = {
            "article.md": "We found a mean of 17 in x.txt and y.txt.",
            "x.txt": "3",
            "y.txt": "17",
        }
        t = self.scan(docs)
        self.assertEqual(t["status"], "unresolved")
        self.assertIn("Several", t["issues"][0])
        docs["article.md"] = "We found a mean of 17 in x.txt."
        docs["x.txt"] = "3" * 1048577
        self.assertEqual(self.scan(docs)["values"]["status"], "unchecked")

    def test_declared_io_conflict(self):
        docs = {
            "article.md": "We found a mean of 17 in x.txt.",
            "x.txt": "17",
            "other.csv": "1",
            "raw.csv": "1",
            "a.py": "open('other.csv')\nopen('x.txt','w')",
        }
        action = read(DEMO / "ro-crate-metadata.json")["@graph"][-1]
        action.update(
            instrument={"@id": "a.py"},
            object={"@id": "raw.csv"},
            result={"@id": "x.txt"},
        )
        t = self.scan(docs, [action])
        self.assertEqual(t["status"], "incomplete")
        self.assertIn("Static reads disagree", t["issues"][0])

    def test_web(self):
        app = Studio(self.root)
        job = app.start("sample", "test")
        app.pool.shutdown()
        folder = app.folder(job["id"])
        d = read(folder / "draft.json")
        before = preview(folder, d)
        self.assertEqual(before["science"]["claims"][0]["trace"]["status"], "inferred")
        d["accepted"] = before["available_runs"]
        d["fields"].update(license="CC0-1.0", datePublished="2026-03-08")
        app.submit(job["id"], d, True)
        t = read(folder / "assessment.json")["science"]["claims"][0]["trace"]
        self.assertEqual(t["status"], "recorded")
        self.assertEqual(t["values"]["status"], "numeric_match")
