import tempfile
from pathlib import Path
import unittest
from crateprep.workflow_checks import command, imports, test_targets as assertion_reads
from crateprep.readiness import inspect


class WorkflowEvidence(unittest.TestCase):
    def test_commands(self):
        for line in [
            "Python 3.11.9",
            "Python version 3.11",
            "python -m pip install pandas",
            'python -c "print(2)"',
        ]:
            self.assertIsNone(command(line))
        for line, name in [
            ('$ python3 -I "job one.py"', "job one.py"),
            ('source("code/base.R")', "code/base.R"),
            ('rmarkdown::render("analyses/EDA.Rmd")', "analyses/EDA.Rmd"),
            ("Rscript --vanilla model.R", "model.R"),
        ]:
            self.assertEqual(command(line), name)

    def test_imports(self):
        self.assertEqual(
            set(
                imports(
                    "src/x.py",
                    "import json, sklearn, helper\nfrom PIL import Image\nfrom . import test",
                    {"src/helper.py"},
                )
            ),
            {"sklearn", "PIL"},
        )
        self.assertEqual(
            set(imports("x.R", "library(ggplot2)\nlibrary(stats)", set())), {"ggplot2"}
        )

    def test_assertions(self):
        self.assertFalse(assertion_reads("def test_one():\n    assert 1 == 1"))
        self.assertEqual(
            assertion_reads(
                "def test_file():\n    x=Path('results/n').read_text()\n    assert float(x)==10"
            ),
            [("results/n", 3)],
        )

    def test_scope_and_conflict(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            files = {
                "job/process.py": "import pandas as pd\nx=pd.read_csv('first.csv')\nx.to_csv('results.csv')",
                "job/first.csv": "1",
                "job/other.csv": "2",
                "job/results.csv": "1",
                "job/steps.adoc": "python missing.py\nPython 3.12.1",
                "other/README.md": "python process.py\nInstall pandas\nExpected value of results.csv is 1.",
            }
            graph = [{"@id": "./", "@type": "Dataset"}]
            for f, body in files.items():
                (root / f).parent.mkdir(exist_ok=True)
                (root / f).write_text(body)
                graph.append({"@id": f, "@type": "File"})
            graph.append(
                {
                    "@id": "#run",
                    "@type": "CreateAction",
                    "object": {"@id": "job/other.csv"},
                    "instrument": {"@id": "job/process.py"},
                    "result": {"@id": "job/results.csv"},
                    "startTime": "2025-01-01T10:00:00Z",
                    "endTime": "2025-01-01T10:10:00Z",
                    "actionStatus": "http://schema.org/CompletedActionStatus",
                }
            )

            def check():
                return {c["id"]: c for c in inspect(root, graph)["checks"]}

            before = check()
            for k in ("trace", "command", "verification", "environment"):
                self.assertEqual(before[k]["status"], "gap")
            self.assertIn("first.csv", str(before["trace"]["evidence"]))
            graph[-1]["object"]["@id"] = "job/first.csv"
            (root / "job/steps.adoc").write_text(
                "python process.py\nPython 3.12.1\nInstall pandas==2.2.3\nExpected value of results.csv is 1."
            )
            after = check()
            self.assertEqual(after["trace"]["status"], "met")
            for k in ("command", "verification", "environment"):
                self.assertEqual(after[k]["status"], "review")
