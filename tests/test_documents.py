import tempfile
import unittest
from pathlib import Path

from crateprep.core import database, scan


class DocumentTests(unittest.TestCase):
    def collect(self, readme="", **files):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        source = base / "project"
        source.mkdir()
        if readme:
            files["README.md"] = readme
        for key, text in files.items():
            (source / key).write_text(text, encoding="utf8")
        self.info = scan(source, base / "state")
        db = database(base / "state")
        self.addCleanup(db.close)
        self.evidence = list(db.execute("SELECT * FROM evidence"))
        return self.info["fields"]

    def test_decoration(self):
        actual = self.collect(
            '# Rivers <a href="x"><img src="logo"></a>\n\n<!-- badges -->\n[![test](badge)](link)\n\n## Overview\n\nStream width.'
        )
        self.assertEqual(actual, {"name": "Rivers", "description": "Stream width."})

    def test_spaces(self):
        self.assertEqual(
            self.collect("# Rivers\n\n&nbsp; &#160;\n\nDepths.")["description"],
            "Depths.",
        )

    def test_rst(self):
        self.assertEqual(
            self.collect(
                **{
                    "README.rst": "=====\nAtlas\n=====\n\n.. image:: logo\n    :target: url\n\nCity boundaries."
                }
            ),
            {"name": "Atlas", "description": "City boundaries."},
        )

    def test_setext(self):
        self.assertEqual(
            self.collect(
                "Walking trends\n------\n\n**Note: draft**\n\nPedestrian counts."
            )["description"],
            "Pedestrian counts.",
        )

    def test_ignore_installation(self):
        self.assertEqual(self.collect("# Installation\n\npip install library"), {})

    def test_fenced_example(self):
        self.assertEqual(
            self.collect("~~~\n# Misleading\nExample\n~~~\n# Real\n\nMeasurements."),
            {"name": "Real", "description": "Measurements."},
        )

    def test_copyright(self):
        self.assertEqual(
            self.collect("# Measurements\n\nCopyright 2024 Some Research Group"),
            {"name": "Measurements"},
        )

    def test_r_description(self):
        fields = self.collect(
            "# lake\n\nPackage docs.",
            DESCRIPTION="Package: Lake\nDescription: A study of\n  algae.\nLicense: MIT\nDate: 2020-01-01",
        )
        self.assertEqual(fields, {"name": "lake", "description": "A study of algae."})
        self.assertTrue(
            any(r["subject"] == "./" and r["location"] == "L2-3" for r in self.evidence)
        )
        self.assertTrue(any(r["value"] == "Package docs." for r in self.evidence))

    def test_unrelated_package(self):
        self.assertEqual(
            self.collect(
                "# Rainfall",
                DESCRIPTION="Package: Tools\nDescription: A plotting library.\nLicense: MIT",
            ),
            {"name": "Rainfall"},
        )

    def test_linked_subject(self):
        self.assertEqual(
            self.collect("The [Stream Atlas](https://example.org) contains records.")[
                "name"
            ],
            "Stream Atlas",
        )

    def test_datapackage(self):
        fields = self.collect(
            **{
                "datapackage.json": '{"title":"Ferns","name":"ferns-db","description":"Wild ferns.","licenses":[{"name":"MIT"}],"created":"2025-01-01"}'
            }
        )
        self.assertEqual(fields, {"name": "Ferns", "description": "Wild ferns."})

    def test_declared_conflict(self):
        fields = self.collect(
            **{
                "datapackage.json": '{"description":"X"}',
                "project-metadata.json": '{"description":"Y"}',
            }
        )
        self.assertNotIn("description", fields)
        self.assertIn("description", self.info["required"])

    def test_broken_metadata(self):
        self.assertEqual(
            self.collect("# Atlas", **{"datapackage.json": "[]"}), {"name": "Atlas"}
        )
        self.assertTrue(self.info["skipped_or_warned"])
