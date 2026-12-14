import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from crateprep.core import META, ReviewRequired, database, review, scan
from crateprep.export import build, validate
from crateprep.relations import analyze, classify, flow, parse
from crateprep.semantic import from_rules, save, select, stored


class PathTests(unittest.TestCase):
    def label(self, script, target="data/file.csv", source="work.py"):
        return classify(source, target, parse(source, script.encode()))["rules"]

    def test_python_folder(self):
        self.assertEqual(self.label("p=Path('data')/'file.csv'\np.read_text()"), "R")

    def test_python_write(self):
        self.assertEqual(
            self.label("p='file'\nPath(f'data/{p}.csv').write_text('v')"), "W"
        )

    def test_argument(self):
        self.assertEqual(
            self.label(
                "def load(folder,name):\n    df=pd.read_csv(os.path.join(folder,name))\nload('data', name='file.csv')"
            ),
            "R",
        )

    def test_unknown_argument(self):
        self.assertEqual(
            self.label(
                "def load(folder,name):\n    df=pd.read_csv(os.path.join(folder,name))\nload('data', name=user_input())"
            ),
            "N",
        )

    def test_reassignment(self):
        self.assertEqual(self.label("p='data/file.csv'\np=dynamic()\nopen(p)"), "N")

    def test_branch(self):
        self.assertEqual(
            self.label("p='data/file.csv'\nif cond: p=other()\nopen(p)"), "N"
        )

    def test_path_open(self):
        self.assertEqual(
            self.label("p=Path('data/file.csv')\nwith p.open('w') as f: pass"), "W"
        )

    def test_r_var(self):
        self.assertEqual(
            self.label(
                "p <- file.path('data','file.csv')\nwrite.csv(tbl,file=p)",
                source="work.R",
            ),
            "W",
        )

    def test_here(self):
        self.assertEqual(
            self.label("read_csv(here::here('data','file.csv'))", source="work.R"), "R"
        )

    def test_ambiguous_template(self):
        self.assertEqual(self.label("open(f'data/{unknown}.csv','w')"), "N")

    def test_challenge_memory(self):
        self.assertEqual(self.label("p = 'data/file.csv'\nprint(p)"), "N")


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.src = base / "source"
        self.src.mkdir()
        self.state = base / "state"
        self.dest = base / "release"
        (self.src / "README.md").write_text(
            "# Survey\n\nField observations of bird species.\n\n`a.csv` contains species codes used by `b.csv`."
        )
        (self.src / "a.csv").write_text("name\n")
        (self.src / "b.csv").touch()
        (self.src / "make.py").write_text("open('a.csv','w')")
        (self.src / "use.py").write_text("open('a.csv')")
        scan(self.src, self.state)
        self.db = database(self.state)
        self.addCleanup(self.db.close)
        self.terms = ["license=CC0-1.0", "datePublished=2026-01-01"]

    def test_discovery(self):
        from crateprep.relations import discover

        self.assertEqual(
            discover(self.db)["artifacts"][0]["role"], "intermediate candidate"
        )
        self.assertEqual(discover(self.db, 1)["discovery"]["remaining"], 1)

    def test_discovery_ambiguity(self):
        from crateprep.relations import discover

        sub = self.src / "sub"
        sub.mkdir()
        (sub / "a.csv").touch()
        (sub / "analyze.py").write_text("open('a.csv')")
        scan(self.src, self.state)
        self.assertEqual(
            discover(self.db)["discovery"]["skipped"][0]["reason"], "ambiguous filename"
        )

    def test_flow(self):
        analyze(self.db, "make.py", ["a.csv"])
        analyze(self.db, "use.py", ["a.csv"])
        self.assertEqual(
            flow(self.db)["artifacts"][0]["role"], "intermediate candidate"
        )

    def test_subject_specific(self):
        doc = save(self.db)
        self.assertEqual(len(doc["mentions"]), 2)
        self.assertEqual(
            [r["subject"] for r in doc["proposals"] if r["field"] == "description"],
            ["a.csv"],
        )

    def test_opt_in(self):
        save(self.db)
        review(self.db, self.terms, True)
        build(self.db, self.dest)
        graph = json.loads((self.dest / META).read_bytes())["@graph"]
        self.assertNotIn("keywords", graph[1])
        self.assertFalse(any("mentions" in n for n in graph))

    def test_approved(self):
        report = save(self.db)
        select(self.db, ",".join(str(p["id"]) for p in report["proposals"]))
        review(self.db, self.terms, True)
        build(self.db, self.dest)
        graph = json.loads((self.dest / META).read_bytes())["@graph"]
        self.assertEqual(graph[1]["keywords"], ["ecology", "field observation"])
        self.assertEqual(
            len(next(n for n in graph if n["@id"] == "README.md")["mentions"]), 2
        )
        self.assertFalse(validate(self.dest))

    def test_selection_reopens(self):
        save(self.db)
        review(self.db, self.terms, True)
        select(self.db, "1")
        with self.assertRaises(ReviewRequired):
            build(self.db, self.dest)

    def test_rescan(self):
        save(self.db)
        select(self.db, "1")
        self.db.commit()
        scan(self.src, self.state)
        self.assertIsNone(stored(self.db))

    def test_unrecognized_id(self):
        save(self.db)
        with self.assertRaises(ValueError):
            select(self.db, "12345")

    def test_changed_doc(self):
        (self.src / "README.md").write_text("# Changed")
        with self.assertRaises(ValueError):
            save(self.db)

    def test_no_overwrite(self):
        save(self.db)
        select(self.db, "1")
        with self.assertRaises(ValueError):
            save(self.db)

    def test_disagree(self):
        class Fake:
            digest = "test"

        with patch("crateprep.semantic.from_model", return_value=["health", "survey"]):
            props = save(self.db, Fake())["proposals"]
        self.assertEqual(
            [p["value"] for p in props if p["field"] == "domain"], ["ecology"]
        )
        self.assertIn("health", [r["value"] for r in stored(self.db)["withheld"]])
        # Preserve conflict protection for alternatives with supporting passages.
        readme = self.src / "README.md"
        self.db.commit()
        readme.write_text("# Study\n\nPatient outcomes alongside bird species records.")
        scan(self.src, self.state)
        with patch("crateprep.semantic.from_model", return_value=["health", "unknown"]):
            props = save(self.db, Fake())["proposals"]
        ids = [str(p["id"]) for p in props if p["field"] == "domain"]
        self.assertEqual(len(ids), 2)
        with self.assertRaises(ValueError):
            select(self.db, ",".join(ids))

    def test_cross_domain(self):
        self.assertEqual(
            from_rules([{"text": "Aviation flights and an ecosystem"}])[0], "unknown"
        )
