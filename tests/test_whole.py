import json
import tempfile
import unittest
from pathlib import Path

from crateprep.core import META, database, review, scan
from crateprep.export import build, validate
from crateprep.relations import parse
from crateprep.research import retrieve
from crateprep.semantic import save, select


class WholeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.state = self.base / "state"

    def write(self, path, text):
        (self.repo / path).write_text(text)

    def test_package(self):
        self.write(
            "DESCRIPTION",
            "Package: Rain\nDescription: A study of annual rain.\nLicense: MIT\nDate: 2011-04-04",
        )
        self.assertFalse(scan(self.repo, self.state)["fields"])
        fields = scan(self.repo, self.state, package_root=True)["fields"]
        self.assertEqual(
            fields, {"name": "Rain", "description": "A study of annual rain."}
        )

    def test_missing_package(self):
        with self.assertRaises(ValueError):
            scan(self.repo, self.state, package_root=True)

    def test_notebook(self):
        self.write(
            "n.ipynb",
            json.dumps(
                {
                    "cells": [
                        {
                            "cell_type": "markdown",
                            "source": ["A simulation study of temperature."],
                        },
                        {
                            "cell_type": "code",
                            "source": ["print(42)"],
                            "outputs": [{"text": "secret output"}],
                        },
                    ]
                }
            ),
        )
        scan(self.repo, self.state)
        with database(self.state) as db:
            packet, _skipped = retrieve(db)
            self.assertEqual([x["location"] for x in packet], ["cell1:L1"])
            self.assertNotIn("secret output", str(packet))
            self.write("n.ipynb", "{}")
            with self.assertRaises(ValueError):
                retrieve(db)

    def test_manifest(self):
        self.write(
            "pyproject.toml",
            '[project]\ndescription="Linear regression study"\nsecret="sensitive data"',
        )
        self.write("article.tex", "A simulation of a city transport network.")
        scan(self.repo, self.state)
        with database(self.state) as db:
            packet, _ = retrieve(db)
            self.assertEqual({e["kind"] for e in packet}, {"manifest", "publication"})
            self.assertNotIn("sensitive", str(packet))

    def test_rmd(self):
        source = b'read.csv("outside.csv")\n```{r fig}\nx <- readRDS("input.rds")\nggsave(filename = "chart.pdf")\n```\n'
        self.assertEqual(
            parse("a.qmd", source)[0],
            [("input.rds", "R", "L3"), ("chart.pdf", "W", "L4")],
        )

    def test_review(self):
        self.write("a.py", "data = read_csv('x.csv')\nplot.savefig('fig.png')")
        self.write("x.csv", "x\n1")
        self.write("fig.png", "test artifact")
        scan(self.repo, self.state)
        with database(self.state) as db:
            x = save(db, research=True)
            self.assertEqual(
                x["pathways"],
                [{"script": "a.py", "inputs": ["x.csv"], "outputs": ["fig.png"]}],
            )
            ids = [
                str(p["id"]) for p in x["proposals"] if p["origin"] == "static-access"
            ]
            self.assertEqual(len(ids), 2)
            select(db, ",".join(ids))
            review(
                db,
                [
                    "license=CC0",
                    "name=Plot",
                    "description=Example",
                    "datePublished=2026-01-01",
                ],
                True,
            )
            out = self.base / "crate"
            build(db, out)
            self.assertEqual(validate(out), [])
            nodes = {
                x["@id"]: x for x in json.loads((out / META).read_text())["@graph"]
            }
            self.assertEqual(
                {x["@id"] for x in nodes["a.py"]["mentions"]}, {"x.csv", "fig.png"}
            )
