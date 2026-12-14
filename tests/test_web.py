import copy
import json
import threading
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from crateprep.web import META, Studio, read, server, unpack


class StudioTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = Studio(self.root)
        self.addCleanup(self.app.pool.shutdown)

    def sample(self):
        self.key = self.app.start("sample", "Demo")["id"]
        self.app.pool.shutdown()
        self.path = self.app.folder(self.key)
        self.data = read(self.path / "extraction.json")
        return read(self.path / "draft.json")

    def test_roundtrip(self):
        draft = self.sample()
        self.assertEqual(len(self.data["model_decisions"]), 2)
        props = self.data["proposals"]
        self.assertTrue(
            any("Jane" in e.get("text", "") for p in props for e in p["evidence"])
        )
        draft["fields"].update(
            name="Human title", license="CC0-1.0", datePublished="2026-03-08"
        )
        draft["extras"]["author"] = "Reviewer Example"
        draft["accepted"] = [p["id"] for p in props]
        draft["edits"]["1"] = "Revised tag"
        self.app.submit(self.key, draft, True)
        with ZipFile(self.path / "crate.zip") as archive:
            graph = json.loads(archive.read(META))["@graph"]
            self.assertEqual(archive.testzip(), None)
        root = next(n for n in graph if n["@id"] == "./")
        self.assertEqual(root["name"], "Human title")
        self.assertIn("Revised tag", root["keywords"])
        self.assertIn("Reviewer Example", [n.get("name") for n in graph])
        self.assertEqual(read(self.path / "extraction.json"), self.data)
        self.assertFalse(self.app.submit(self.key, draft, False)["approved"])

    def test_stale(self):
        d = self.sample()
        self.app.submit(self.key, copy.deepcopy(d), False)
        with self.assertRaisesRegex(ValueError, "newer"):
            self.app.submit(self.key, d, False)

    def test_validation(self):
        d = self.sample()
        with self.assertRaisesRegex(ValueError, "four required"):
            self.app.submit(self.key, d, True)
        d["accepted"] = [999]
        with self.assertRaisesRegex(ValueError, "Unknown proposal"):
            self.app.submit(self.key, d, False)

    def test_archive(self):
        f = self.root / "a.zip"
        with ZipFile(f, "w") as z:
            z.writestr("../outside", "bad")
        with self.assertRaises(ValueError):
            unpack(f, self.root, False)
        with ZipFile(f, "w") as z:
            z.writestr("folder/README.md", "# Title\n\nOur project.")
        job = self.app.start("zip", "Title", f)
        self.app.pool.shutdown()
        data = read(self.app.folder(job["id"]) / "extraction.json")
        self.assertEqual(data["fields"]["name"], "Title")
        self.assertFalse(data["model_decisions"])

    def test_http(self):
        srv = server(self.app, 0)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        conn = HTTPConnection("127.0.0.1", srv.server_port, timeout=3)
        self.addCleanup(conn.close)

        def request(url, method="GET", headers=None):
            conn.request(method, url, headers=headers or {})
            r = conn.getresponse()
            r.read()
            return r

        self.assertEqual(request("/projects").status, 403)
        cookie = request("/").getheader("Set-Cookie").split(";")[0]
        self.assertEqual(request("/projects", headers={"Cookie": cookie}).status, 200)
        self.assertEqual(request("/delete", "POST", {"Cookie": cookie}).status, 403)
        self.assertEqual(request("/", headers={"Host": "external.example"}).status, 403)
        self.sample()
        self.assertEqual(
            request("/download/" + self.key, headers={"Cookie": cookie}).status, 400
        )
