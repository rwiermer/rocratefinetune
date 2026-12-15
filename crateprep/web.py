"""Loopback-only project extraction, editing, and reviewed RO-Crate export."""

import argparse
import contextlib
import copy
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import tempfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import science
from .context import MULTI
from .core import FIELDS, META, database, review, scan, valid_day
from .export import build, validate
from .registry import orcid
from .semantic import save, select, semantic_prompt

STATIC = Path(__file__).parent / "studio"
LIMIT = 512 * 1024**2
COUNT = 10000


def write(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf8")
    tmp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def safe(name):
    if (
        not isinstance(name, str)
        or len(name) > 1024
        or any(ord(c) < 32 for c in name)
        or ":" in name
        or "\\" in name
        or any(x in ("", "..", ".") for x in name.split("/"))
    ):
        raise ValueError("Unsafe project path")
    return name


def unpack(source, root, folder):
    with contextlib.ExitStack() as stack:
        if folder:
            stream = stack.enter_context(source.open("rb"))
            header = stream.readline(3000001)
            if not header.endswith(b"\n"):
                raise ValueError("Invalid folder manifest")
            entries = json.loads(header)
            if not isinstance(entries, list):
                raise ValueError("Invalid file list")
            files = [(safe(f["path"]), f["size"], None) for f in entries]
        else:
            z = stack.enter_context(zipfile.ZipFile(source))
            files = []
            for f in z.infolist():
                if f.is_dir():
                    continue
                if stat.S_ISLNK(f.external_attr >> 16) or f.flag_bits & 1:
                    raise ValueError("Links and encrypted files are unsupported")
                path = safe(f.filename)
                if not path.startswith("__MACOSX/"):
                    files.append((path, f.file_size, f))
        if not 0 < len(files) <= COUNT:
            raise ValueError("Provide between 1 and 10,000 files")
        if (
            any(type(n) != int or n < 0 for _, n, _ in files)
            or sum(n for _, n, _ in files) > LIMIT
        ):
            raise ValueError("Project exceeds 512 MiB")
        strip = (
            not folder
            and all("/" in x[0] for x in files)
            and len({x[0].split("/")[0] for x in files}) == 1
        )
        for path, size, f in files:
            dst = root / (path.split("/", 1)[1] if strip else path)
            dst.parent.mkdir(parents=True, exist_ok=True)
            with (
                contextlib.nullcontext(stream) if folder else z.open(f) as src,
                dst.open("xb") as out,
            ):
                while size:
                    chunk = src.read(min(size, 1024**2))
                    if not chunk:
                        raise ValueError("Incomplete upload")
                    out.write(chunk)
                    size -= len(chunk)
        if folder and stream.read(1):
            raise ValueError("Unexpected trailing bytes")


def attach_excerpts(root, data):
    # Fill source pointers for small local manifests only, after inference.
    sources = {f["path"]: f for f in data["inventory"]}
    budget = 1500000
    for p in data["proposals"]:
        for e in p["evidence"]:
            f = sources.get(e.get("path"))
            if e.get("text") or not f or f["size"] > 262144 or budget <= 0:
                continue
            raw = (root / safe(f["path"])).read_bytes()
            if hashlib.sha256(raw).hexdigest() != e.get("sha256"):
                continue
            loc = e.get("location") or "/"
            try:
                content = raw.decode("utf-8-sig")
                if loc.startswith("/") and loc != "/":
                    obj = json.loads(content)
                    for key in loc[1:].split("/"):
                        obj = obj[
                            int(key)
                            if isinstance(obj, list)
                            else key.replace("~1", "/").replace("~0", "~")
                        ]
                    content = json.dumps(obj, ensure_ascii=False, indent=2)
                elif m := re.fullmatch(r"L(\d+)(?:-L?(\d+))?", loc):
                    content = "\n".join(
                        content.splitlines()[int(m[1]) - 1 : int(m[2] or m[1])]
                    )
                elif loc != "/":
                    continue
            except (ValueError, TypeError, IndexError, KeyError, RecursionError):
                continue
            e["text"] = content[:1600] + ("…" if len(content) > 1600 else "")
            budget -= len(e["text"])


class Example:
    """Only reuse the recorded adapter decision on its exact example prompt."""

    policy = True

    def __init__(self):
        self.data = read(STATIC / "sample-model.json")
        self.digest = self.data["model_sha256"]
        self.decisions = []

    def predict_tags(self, packet):
        from cratebench.learn import digest

        if digest(semantic_prompt(packet)) != self.data["prompt"]:
            return ["unknown", "unknown"]
        self.decisions = self.data["model_decisions"]
        return self.data["model"]


def initial(data):
    return dict(
        fields={k: data["fields"].get(k, "") for k in FIELDS},
        accepted=[],
        edits={},
        claim_review={},
        extras={"domain": "", "method": "", "author": ""},
        rev=0,
        approved=False,
    )


def clean(value):
    if not isinstance(value, str) or len(value) > 30000 or "\x00" in value:
        raise ValueError("Invalid text or field longer than 30,000 characters")
    return value.strip()


def apply_draft(data, draft):
    proposals = copy.deepcopy(data["proposals"])
    lookup = {str(p["id"]): p for p in proposals}
    if not isinstance(draft["edits"], dict):
        raise ValueError("Invalid edits")
    for key, v in draft["edits"].items():
        p = lookup[key]
        if p["field"] in ("description", "domain", "method", "resourceLicense"):
            p["value"] = clean(v)
            if not p["value"]:
                raise ValueError("Empty proposal. Exclude it instead.")
        elif p["field"] in ("software", "datasetCredit", "relatedWork", "citation"):
            value = p["value"]
            if "name" in v and p["field"] != "datasetCredit":
                value["name"] = clean(v["name"])
                if not value["name"]:
                    raise ValueError("A title is required")
            if "license" in v and p["field"] == "software":
                value["license"] = clean(v["license"])
            if "authors" in v:
                authors = []
                for person in v["authors"]:
                    name = clean(person["name"])
                    if not name:
                        raise ValueError("Enter an author name or remove the entry")
                    a = {
                        "name": name,
                        "@type": "Organization"
                        if person.get("@type") == "Organization"
                        else "Person",
                    }
                    if person.get("@id"):
                        oid = orcid(person["@id"])
                        if not oid or a["@type"] != "Person":
                            raise ValueError("Check the ORCID for " + name)
                        a["@id"] = oid
                    authors.append(a)
                value["authors"] = authors
        else:
            raise ValueError("Only recorded values are editable")
    accepted = set(draft["accepted"])
    if any(type(i) != int or str(i) not in lookup for i in accepted):
        raise ValueError("Unknown proposal")
    for f in ["domain", "method", "author"]:
        v = clean(draft["extras"].get(f, ""))
        if not v:
            continue
        field = "datasetCredit" if f == "author" else f
        value = {"authors": [{"name": v, "@type": "Person"}]} if f == "author" else v
        proposals.append(
            dict(
                id=len(proposals) + 1,
                subject="./",
                field=field,
                value=value,
                evidence=[{"path": None}],
                origin="human",
            )
        )
        accepted.add(len(proposals))
    unique = set()
    for p in proposals:
        if p["id"] not in accepted or p["field"] in MULTI | {"mentions"}:
            continue
        key = p["subject"], p["field"]
        if key in unique:
            raise ValueError("Choose a single " + p["field"] + " for " + p["subject"])
        unique.add(key)
    return proposals, sorted(accepted)


def science_review(data, draft):
    return science.review(
        data.get("science", {"claims": []}),
        draft.get("claim_review", {}),
        {f["path"] for f in data["inventory"]},
    )


def verified_review(data, draft, folder, graph, result):
    from .core import uri
    from .trace import enrich

    files = {uri(r["path"]): r["path"] for r in data["inventory"]}
    return enrich(science_review(data, draft), folder, files, graph, result)


def preview(folder, draft):
    from .context import apply_context
    from .core import uri
    from .readiness import inspect

    data = read(folder / "extraction.json")
    proposals, accepted = apply_draft(data, draft)
    graph = [
        {
            "@id": "./",
            "@type": "Dataset",
            **{k: clean(draft["fields"][k]) for k in FIELDS},
        }
    ]
    graph.extend({"@id": uri(f["path"]), "@type": "File"} for f in data["inventory"])
    apply_context(graph, [p for p in proposals if p["id"] in accepted])
    result = inspect(folder / "project", graph)
    result["science"] = verified_review(data, draft, folder / "project", graph, result)
    result["available_runs"] = [
        p["id"]
        for p in proposals
        if p["field"] == "execution" and p["id"] not in accepted
    ]
    return result


def export(folder, data, draft):
    fields = {k: clean(draft["fields"][k]) for k in FIELDS}
    if not all(fields.values()) or not valid_day(fields["datePublished"]):
        raise ValueError(
            "Complete the four required fields, including a valid publication date"
        )
    proposals, accepted = apply_draft(data, draft)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        tmp = Path(temp)
        with (
            contextlib.closing(database(folder / "state")) as src,
            contextlib.closing(database(tmp / "state", True)) as db,
        ):
            src.backup(db)
            db.execute(
                "UPDATE enrichment SET report=?",
                (json.dumps({"proposals": proposals, "snapshot": 1}),),
            )
            select(db, ",".join(map(str, accepted)) or "none")
            review(db, [k + "=" + v for k, v in fields.items()], True)
            build(db, tmp / "crate")
        if errors := validate(tmp / "crate"):
            raise ValueError("; ".join(errors))
        from .readiness import inspect

        result = inspect(tmp / "crate", read(tmp / "crate" / META)["@graph"], [])
        result["science"] = verified_review(
            data, draft, tmp / "crate", read(tmp / "crate" / META)["@graph"], result
        )
        result["revision"] = draft["rev"] + 1
        result["descriptor_sha256"] = hashlib.sha256(
            (tmp / "crate" / META).read_bytes()
        ).hexdigest()
        write(tmp / "assessment.json", result)
        with zipfile.ZipFile(tmp / "crate.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for path in sorted((tmp / "crate").rglob("*")):
                if path.is_file():
                    z.write(path, path.relative_to(tmp / "crate").as_posix())
        (tmp / "assessment.json").replace(folder / "assessment.json")
        (tmp / "crate.zip").replace(folder / "crate.zip")
        (tmp / "crate" / META).replace(folder / META)


class Studio:
    def __init__(self, home, base=None, adapter=None, pdf=False):
        self.pdf = pdf
        self.home = home.resolve()
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.base, self.adapter = base, adapter
        self.model = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.lock = threading.RLock()
        self.token = secrets.token_urlsafe(32)
        for r in self.list():
            if r["phase"] in ("running", "queued"):
                self.update(
                    self.folder(r["id"]),
                    "failed",
                    "Interrupted. Start a new extraction.",
                )

    def folder(self, key):
        if not re.fullmatch("[a-f0-9]{24}", key):
            raise ValueError("Invalid project")
        return self.home / key

    def list(self):
        return sorted(
            [
                read(p)
                for p in self.home.glob("*/job.json")
                if re.fullmatch("[a-f0-9]{24}", p.parent.name)
            ],
            key=lambda x: -x["created"],
        )

    def update(self, folder, phase, label):
        p = folder / "job.json"
        info = read(p)
        info.update(phase=phase, label=label)
        write(p, info)

    def start(self, kind, name, source=None, package=False, use_model=False):
        if kind not in ("sample", "folder", "zip"):
            raise ValueError("Unknown source")
        if use_model and not self.base:
            raise ValueError("No local model configured")
        key = secrets.token_hex(12)
        folder = self.folder(key)
        folder.mkdir(mode=0o700)
        if source:
            source.replace(folder / "upload")
        job = dict(
            id=key,
            created=time.time(),
            name=clean(name)[:120],
            phase="queued",
            label="Waiting to start",
            kind=kind,
            model=use_model,
            package=package,
        )
        write(folder / "job.json", job)
        self.pool.submit(self.extract, folder, job)
        return job

    def extract(self, folder, job):
        root = folder / "project"
        state = folder / "state"
        try:
            self.update(folder, "running", "Preparing files")
            demo = job["kind"] == "sample"
            if demo:
                shutil.copytree(
                    STATIC / "sample",
                    root,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                )
            else:
                unpack(folder / "upload", root, job["kind"] == "folder")
            self.update(folder, "running", "Hashing files and reading metadata")
            data = scan(root, state, package_root=job["package"])
            if not data["files"]:
                raise ValueError("No eligible files were found")
            model = Example() if demo else None
            if job["model"]:
                self.update(folder, "running", "Loading local model")
                if self.model is None:
                    from cratebench.training import AdapterModel

                    self.model = AdapterModel(self.base, self.adapter, True)
                model = self.model
                model.decisions = []
            self.update(folder, "running", "Extracting evidence and file relationships")
            with contextlib.closing(database(state)) as db, db:
                report = save(db, model, research=True)
                data.update(report)
                data["inventory"] = [
                    dict(x)
                    for x in db.execute(
                        "SELECT path,size,sha256,format FROM files ORDER BY path"
                    )
                ]
            attach_excerpts(root, data)
            self.update(
                folder, "running", "Reviewing scientific claims and result references"
            )
            data["science"] = science.extract(
                root,
                {f["path"]: f["path"] for f in data["inventory"]},
                model if job["model"] else None,
                self.pdf,
            )
            data["mode"] = (
                "Local model"
                if job["model"]
                else "Recorded model · demo"
                if demo
                else "Rules only"
            )
            write(folder / "extraction.json", data)
            write(folder / "draft.json", initial(data))
            self.update(folder, "ready", "Ready for review")
        except Exception as exc:
            self.update(folder, "failed", str(exc)[:400] or "Extraction failed")
            shutil.rmtree(root, ignore_errors=True)
        finally:
            (folder / "upload").unlink(missing_ok=True)

    def submit(self, key, draft, approve):
        with self.lock:
            folder = self.folder(key)
            old = read(folder / "draft.json")
            if draft["rev"] != old["rev"]:
                raise ValueError("A newer draft exists. Reload before editing.")
            data = read(folder / "extraction.json")
            if set(draft["fields"]) != set(FIELDS):
                raise ValueError("Invalid field list")
            for v in draft["fields"].values():
                clean(v)
            apply_draft(data, draft)
            science_review(data, draft)
            if approve:
                export(folder, data, draft)
            draft.update(rev=old["rev"] + 1, approved=approve)
            write(folder / "draft.json", draft)
            return draft


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def headers_for(self, mime, size, name=None, status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self';style-src 'self' 'unsafe-inline';frame-ancestors 'none';base-uri 'none';object-src 'none'",
        )
        if name:
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        if self.path == "/":
            self.send_header(
                "Set-Cookie",
                f"studio{self.server.server_port}={self.server.app.token}; SameSite=Strict; HttpOnly; Path=/",
            )
        self.end_headers()

    def send(self, value, status=200, mime="application/json"):
        b = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.headers_for(mime, len(b), status=status)
        self.wfile.write(b)

    def do_GET(self):
        self.handle_route(False)

    def do_POST(self):
        self.handle_route(True)

    def handle_route(self, post):
        app = self.server.app
        host = "127.0.0.1:" + str(self.server.server_port)
        if (
            self.headers.get("Host") != host
            or self.headers.get("Origin", "http://" + host) != "http://" + host
        ):
            return self.send({"error": "Use the local URL printed at startup"}, 403)
        if not post and self.path in ("/", "/style.css", "/app.js"):
            name, mime = {
                "/": ("index.html", "text/html; charset=utf-8"),
                "/style.css": ("style.css", "text/css"),
                "/app.js": ("app.js", "application/javascript"),
            }[self.path]
            return self.send((STATIC / name).read_bytes(), mime=mime)
        if f"studio{self.server.server_port}={app.token}" not in self.headers.get(
            "Cookie", ""
        ).split("; ") or (post and self.headers.get("X-Studio") != "1"):
            return self.send({"error": "Reload this window to reconnect"}, 403)
        try:
            if post:
                size = int(self.headers.get("Content-Length", "0"))
                if (
                    size < 0
                    or size > LIMIT + 3000001
                    or self.headers.get("Transfer-Encoding")
                ):
                    raise ValueError("Upload exceeds 512 MiB")
                if self.path in ("/zip", "/folder"):
                    from urllib.parse import unquote

                    with tempfile.TemporaryDirectory(dir=app.home) as d:
                        f = Path(d) / "upload"
                        with f.open("wb") as out:
                            while size:
                                chunk = self.rfile.read(min(1024**2, size))
                                if not chunk:
                                    raise ValueError("Upload interrupted")
                                out.write(chunk)
                                size -= len(chunk)
                        return self.send(
                            app.start(
                                self.path[1:],
                                unquote(self.headers.get("X-Name", "Project")),
                                f,
                                self.headers.get("X-Package") == "1",
                                self.headers.get("X-Model") == "1",
                            )
                        )
                if size > 8000000:
                    raise ValueError("Request too large")
                obj = json.loads(self.rfile.read(size))
                if self.path == "/sample":
                    return self.send(
                        app.start("sample", "Coastal station temperatures")
                    )
                if self.path == "/assessment":
                    with app.lock:
                        folder = app.folder(obj["id"])
                        current = read(folder / "draft.json")
                        if obj["draft"]["rev"] != current["rev"]:
                            raise ValueError("Reload the newer draft before assessing.")
                        report = folder / "assessment.json"
                        if (
                            current["approved"]
                            and obj["draft"] == current
                            and report.exists()
                            and read(report)["revision"] == current["rev"]
                        ):
                            return self.send(read(report))
                        return self.send(preview(folder, obj["draft"]))
                if self.path in ("/draft", "/approve"):
                    return self.send(
                        app.submit(obj["id"], obj["draft"], self.path == "/approve")
                    )
                if self.path == "/delete":
                    with app.lock:
                        p = app.folder(obj["id"])
                        if read(p / "job.json")["phase"] in ("queued", "running"):
                            raise ValueError("Wait for extraction to finish")
                        shutil.rmtree(p)
                    return self.send({})
            elif self.path == "/projects":
                return self.send(dict(projects=app.list(), model=bool(app.base)))
            elif match := re.fullmatch(
                r"/(job|download|metadata|audit)/([a-f0-9]{24})", self.path
            ):
                op, key = match.groups()
                folder = app.folder(key)
                info = read(folder / "job.json")
                if op == "job":
                    if info["phase"] == "ready":
                        info.update(
                            data=read(folder / "extraction.json"),
                            draft=read(folder / "draft.json"),
                        )
                    return self.send(info)
                with app.lock:
                    if not read(folder / "draft.json")["approved"]:
                        raise ValueError("Approve the current revision first")
                    if op == "audit":
                        b = json.dumps(
                            dict(
                                job=info,
                                original=read(folder / "extraction.json"),
                                review=read(folder / "draft.json"),
                            ),
                            indent=2,
                        ).encode()
                        self.headers_for("application/json", len(b), "review.json")
                        return self.wfile.write(b)
                    name = "crate.zip" if op == "download" else META
                    file = (folder / name).open("rb")
                with file:
                    self.headers_for(
                        "application/zip"
                        if op == "download"
                        else "application/ld+json",
                        os.fstat(file.fileno()).st_size,
                        name,
                    )
                    return shutil.copyfileobj(file, self.wfile)
            self.send({"error": "Not found"}, 404)
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as e:
            self.send({"error": str(e)[:400]}, 400)


class LoopbackServer(ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer normally performs a reverse DNS lookup at bind time.
        from socketserver import TCPServer

        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


def server(app, port):
    http = LoopbackServer(("127.0.0.1", port), Handler)
    http.app = app
    return http


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workspace", type=Path, default=Path.home() / ".crateprep-studio"
    )
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--base", type=Path)
    parser.add_argument("--adapter", type=Path)
    parser.add_argument(
        "--pdf", action="store_true", help="Include local text PDFs with optional pypdf"
    )
    parser.add_argument("--no-open", action="store_true")
    from . import offline

    offline.add_option(parser)
    args = parser.parse_args()
    if args.adapter and not args.base:
        parser.error("--adapter needs --base")
    try:
        locked = offline.requested(args)
    except ValueError as exc:
        parser.error(str(exc))
    # Create only the loopback listener before locking down the process.
    with server(None, args.port) as http:
        if locked:
            try:
                offline.restrict()
            except OSError as exc:
                parser.error(str(exc))
        app = Studio(args.workspace, args.base, args.adapter, args.pdf)
        http.app = app
        url = "http://127.0.0.1:" + str(http.server_port) + "/"
        print("Crate Studio", url, flush=True)
        if not app.list():
            app.start("sample", "Coastal station temperatures")
        if not locked and not args.no_open:
            import webbrowser

            webbrowser.open(url)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            app.pool.shutdown()


if __name__ == "__main__":
    main()
