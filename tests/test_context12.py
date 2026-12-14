import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from crateprep.context import r_authors, yaml_doc
from crateprep.core import META, database, review, scan
from crateprep.export import build, validate
from crateprep.provenance import executions
from crateprep.registry import lookup, normalize, orcid
from crateprep.semantic import save, select


class Metadata(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name).resolve()
        self.src = self.base / "src"
        self.src.mkdir()
        self.out = self.base / "out"
        self.state = self.base / "state"

    def write(self, name, data):
        (self.src / name).write_text(data)

    def build(self, accept=True):
        scan(self.src, self.state)
        with database(self.state) as db:
            enriched = save(db, research=True)
            if accept:
                select(
                    db, ",".join(str(p["id"]) for p in enriched["proposals"]) or "none"
                )
            review(
                db,
                [
                    "license=reviewed",
                    "datePublished=2026-01-01",
                    "name=Demo",
                    "description=Summary",
                ],
                True,
            )
            build(db, self.out)
            self.assertEqual(validate(self.out), [])
            nodes = {
                x["@id"]: x for x in json.loads((self.out / META).read_text())["@graph"]
            }
            return enriched, nodes

    def test_orcid(self):
        self.assertEqual(
            orcid("0000-0003-0991-950X"), "https://orcid.org/0000-0003-0991-950X"
        )
        self.assertIsNone(orcid("0000-0003-0991-9508"))

    def test_author_roles(self):
        people = r_authors(
            "Author: Alex Smith [aut, cre] (one, two), Other [ctb],\n  Jan Smith [aut] (ORCID: <https://orcid.org/0000-0003-0991-950X>)"
        )
        self.assertEqual([x["name"] for x in people], ["Alex Smith", "Jan Smith"])
        self.assertIn("@id", people[1])

    def test_cff(self):
        self.write(
            "CITATION.cff",
            """title: Example data
type: dataset
authors:
- family-names: Example
  given-names: Test
  orcid: 0000-0003-0991-950X
preferred-citation:
  title: A separate article
  doi: 10.1234/abc
  authors:
  - family-names: Other
license: MIT
""",
        )
        _, nodes = self.build()
        root = nodes["./"]
        self.assertEqual(
            root["author"], [{"@id": "https://orcid.org/0000-0003-0991-950X"}]
        )
        paper = nodes[root["citation"][0]["@id"]]
        self.assertEqual(nodes[paper["author"][0]["@id"]]["name"], "Other")
        self.assertEqual(root["license"], "reviewed")

    def test_review_gate(self):
        self.write("CITATION.cff", "authors: [{family-names: Someone}]\ntype: dataset")
        _, nodes = self.build(False)
        self.assertNotIn("author", nodes["./"])

    def test_cff_bad_input(self):
        for text in [
            "x: &a [1]\ny: *a",
            "x: 1\nx: 2",
            'x: !!python/object/apply:os.system ["false"]',
        ]:
            with self.assertRaises(ValueError):
                yaml_doc(text)

    def test_licenses(self):
        self.write("x.csv", "data")
        self.write(
            "datapackage.json",
            json.dumps(
                {"resources": [{"path": "x.csv"}], "licenses": [{"name": "CC-BY-4.0"}]}
            ),
        )
        self.write(
            "pyproject.toml", '[project]\nname="Example"\nlicense="BSD-3-Clause"'
        )
        self.write("LICENSE", "MIT License")
        _, n = self.build()
        self.assertEqual(n["x.csv"]["license"], "CC-BY-4.0")
        self.assertEqual(n["./"]["license"], "reviewed")
        self.assertEqual(n[n["./"]["mentions"][0]["@id"]]["license"], "BSD-3-Clause")
        self.assertNotIn("license", n["LICENSE"])

    def test_manifest_no_inheritance_to_code(self):
        self.write("data.csv", "data")
        self.write("script.py", "pass")
        self.write(
            "datapackage.json",
            '{"resources":[{"path":"data.csv","licenses":[{"name":"A"},{"name":"B"}]}]}',
        )
        _, n = self.build()
        self.assertNotIn("license", n["data.csv"])
        self.assertNotIn("license", n["script.py"])

    def test_registry(self):
        key = "10.1234/test"
        cross = json.dumps(
            dict(
                message=dict(
                    DOI=key,
                    title=["Paper"],
                    author=[dict(given="Test", family="Researcher")],
                )
            )
        ).encode()
        dc = json.dumps(
            dict(
                data=dict(
                    attributes=dict(
                        doi=key,
                        titles=[dict(title="Data")],
                        creators=[dict(name="Lab", nameType="Organizational")],
                    )
                )
            )
        ).encode()
        self.assertEqual(
            normalize(key, "crossref", cross)["authors"][0]["name"], "Test Researcher"
        )
        self.assertEqual(
            normalize(key, "datacite", dc)["authors"][0]["@type"], "Organization"
        )
        with self.assertRaises(ValueError):
            normalize("10.1234/other", "crossref", cross)
        self.assertIsNone(lookup(key, self.base))
        with self.assertRaises(ValueError):
            lookup("https://invalid/path", self.base, True)

    def test_offline(self):
        self.write("README.md", "# Example\n\nSee https://doi.org/10.1234/hello.")
        with patch("crateprep.registry.build_opener", side_effect=AssertionError):
            report, _ = self.build()
        self.assertEqual(report["doi_records"][0]["doi"], "10.1234/hello")

    def test_trace(self):
        t = "task_id\thash\tname\tstatus\texit\n1\t1/2\tFirst\tFAILED\t1\n2\t2/3\tSecond\tCOMPLETED\t0\n"
        self.assertEqual(
            [r["name"] for _, r in executions("trace.txt", t, set())], ["Second"]
        )

    def test_plan_is_not_execution(self):
        self.write("Snakefile", 'rule plot:\n    shell: "echo nothing"')
        self.write(
            "workflow-run.json",
            '{"schema":"crateprep-run/1","runs":[{"status":"failed","exitCode":1}]}',
        )
        report, n = self.build()
        self.assertIn("workflow", [p["field"] for p in report["proposals"]])
        self.assertNotIn("CreateAction", [x["@type"] for x in n.values()])

    def test_missing_output(self):
        rec = dict(
            status="completed",
            exitCode=0,
            name="run",
            startTime="2026-01-01T10:00:00Z",
            endTime="2026-01-01T11:00:00Z",
            instrument="a.py",
            inputs=[],
            outputs=["missing"],
        )
        with self.assertRaises(ValueError):
            list(
                executions(
                    "workflow-run.json",
                    json.dumps(dict(schema="crateprep-run/1", runs=[rec])),
                    {"a.py"},
                )
            )

    def test_context_links(self):
        self.write("CITATION.cff", "type: dataset\nauthors: [{family-names: Sample}]")
        self.build()
        p = self.out / META
        doc = json.loads(p.read_text())
        doc["@graph"][1]["author"] = [{"@id": "#missing"}]
        p.write_text(json.dumps(doc))
        self.assertTrue(validate(self.out))

    def test_authors_at_r(self):
        from crateprep.context import literal_authors

        d = 'Authors@R: c(person("Anne", "Example", role=c("aut","cre"), comment=c(ORCID="0000-0003-0991-950X")),\n person("Other", "Editor", role="ctb"))'
        self.assertEqual(
            literal_authors(d),
            [
                {
                    "name": "Anne Example",
                    "@type": "Person",
                    "@id": "https://orcid.org/0000-0003-0991-950X",
                }
            ],
        )
        self.assertEqual(literal_authors('Authors@R: source("a.R")'), [])

    def test_nested_comments(self):
        self.assertEqual(
            len(
                r_authors(
                    "Author: A Example [aut] (analysis, tables), B Example [ctb] (data, plotting)"
                )
            ),
            1,
        )

    def test_software_scope(self):
        self.write(
            "DESCRIPTION",
            "Package: Rain\nVersion: 1.2\nURL: https://example.org\nLicense: MIT\nAuthor: First Example [aut]",
        )
        _, n = self.build()
        item = n[n["./"]["mentions"][0]["@id"]]
        self.assertEqual(item["@type"], "SoftwareApplication")
        self.assertEqual(item["version"], "1.2")
        self.assertNotIn("author", n["./"])

    def test_recorded_demo(self):
        from records import ROOT

        self.assertEqual(validate(ROOT / "recorded-crate"), [])
        nodes = json.loads((ROOT / "recorded-crate" / META).read_text())["@graph"]
        (action,) = [n for n in nodes if n["@type"] == "CreateAction"]
        self.assertEqual(action["result"], [{"@id": "results/means.csv"}])

    def test_offline_snapshot(self):
        from records import ROOT

        reg = json.loads((ROOT / "whole/registry.json").read_text())
        with patch("crateprep.registry.build_opener", side_effect=AssertionError):
            self.assertEqual(
                lookup("10.5281/zenodo.3960218", reg)["provider"], "datacite"
            )
            self.assertEqual(
                lookup("10.3389/fpsyt.2020.00292", reg)["provider"], "crossref"
            )
