"""Deterministic snapshot and evidence collection. Never import project code."""

import fnmatch
import hashlib
import json
import os
import re
import sqlite3
import stat
import tomllib
from datetime import date
from pathlib import Path
from urllib.parse import quote

from .documents import datapackage, r_fields, readme, reconcile

SPEC = "https://w3id.org/ro/crate/1.2"
META = "ro-crate-metadata.json"
FIELDS = ("name", "description", "license", "datePublished")
SKIP = (
    "__pycache__",
    "node_modules",
    "venv",
    "renv",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "id_rsa*",
    "credentials*",
    "secrets*",
    "*.sqlite*",
    "ro-crate-metadata.jsonld",
    META,
    "ro-crate-preview.html",
)
FORMATS = {
    ".csv": "text/csv",
    ".tsv": "text/tab-separated-values",
    ".json": "application/json",
    ".md": "text/markdown",
    ".txt": "text/plain",
    ".png": "image/png",
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".xml": "application/xml",
    ".html": "text/html",
    ".zip": "application/zip",
}
LIMIT = 512 * 1024


class ReviewRequired(Exception):
    pass


def uri(path):
    return quote(path, safe="/")


def valid_day(value):
    try:
        return date.fromisoformat(value).isoformat() == value
    except (ValueError, TypeError):
        return False


def database(state, create=False):
    if create:
        state.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = state / "evidence.sqlite3"
    if file.is_symlink() or (not create and not file.is_file()):
        raise ValueError("Missing or unsafe evidence database. Run scan first.")
    db = sqlite3.connect(file)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS snapshot(id INTEGER PRIMARY KEY, source TEXT,
        digest TEXT, excluded TEXT, approved INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS files(snapshot INTEGER, path TEXT, size INTEGER,
        sha256 TEXT, format TEXT, PRIMARY KEY(snapshot,path));
    CREATE TABLE IF NOT EXISTS evidence(snapshot INTEGER, subject TEXT, field TEXT,
        value TEXT, path TEXT, location TEXT, rule TEXT);
    CREATE TABLE IF NOT EXISTS decisions(snapshot INTEGER, field TEXT, value TEXT,
        PRIMARY KEY(snapshot,field));
    """)
    return db


def current(db):
    row = db.execute("SELECT * FROM snapshot ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        raise ValueError("No complete scan")
    return row


def walk(root, patterns, warnings):
    def error(exc):
        raise exc

    for folder, dirs, names in os.walk(root, onerror=error):
        dirs.sort()
        file_names = set(names)
        for name in sorted(dirs + names):
            file = Path(folder) / name
            path = file.relative_to(root).as_posix()
            kind = file.lstat().st_mode
            if (
                name.startswith(".")
                or any(fnmatch.fnmatchcase(name.lower(), s) for s in SKIP)
                or any(fnmatch.fnmatchcase(path, s) for s in patterns)
                or not (stat.S_ISDIR(kind) or stat.S_ISREG(kind))
            ):
                warnings.append(path)
                if name in dirs:
                    dirs.remove(name)
            elif name in file_names:
                yield path


def read_file(file, capture=False, dest=None):
    digest = hashlib.sha256()
    size = 0
    data = bytearray()
    with file.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
            size += len(block)
            if capture and size <= LIMIT:
                data.extend(block)
            if dest is not None:
                dest.write(block)
    return size, digest.hexdigest(), data if size <= LIMIT else None


def extract(path, data):
    text = data.decode("utf-8-sig")
    if path.lower() in ("readme.md", "readme.txt", "readme.rst"):
        yield from readme(text)
    elif path == "datapackage.json":
        yield from datapackage(path, text)
    elif path == "project-metadata.json":
        info = json.loads(text)
        if not isinstance(info, dict):
            raise ValueError("expected an object")
        for field in FIELDS:
            if field in info:
                value = info[field]
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f"invalid {field}")
                yield "./", field, value.strip(), "/" + field, "dataset-declaration"
    elif path == "pyproject.toml":
        project = tomllib.loads(text).get("project", {})
        if not isinstance(project, dict):
            raise ValueError("invalid project")
        for field in ("name", "version", "description", "license"):
            if isinstance(project.get(field), str):
                yield (
                    path,
                    field,
                    project[field],
                    "project." + field,
                    "software-declaration",
                )
    elif path == "DESCRIPTION":
        yield from r_fields(path, text)
    elif path == "CITATION.cff":
        for i, line in enumerate(text.splitlines(), 1):
            match = re.fullmatch(r"(title|doi|license|version):[ \t]+([^#>|]+)", line)
            if match:
                yield path, match[1], match[2].strip(), f"L{i}", "cff-literal-hint"


def scan(root, state, exclude=(), *, package_root=False):
    if not root.is_dir() or state.is_relative_to(root) or root.is_relative_to(state):
        raise ValueError(
            "Use an existing project and a separate, non-overlapping state directory"
        )
    warnings = []
    with database(state, True) as db:
        previous = db.execute("SELECT source FROM snapshot LIMIT 1").fetchone()
        if previous and previous[0] != str(root):
            raise ValueError("State belongs to a different project")
        sid = db.execute(
            "INSERT INTO snapshot(source,excluded) VALUES(?,?)",
            (str(root), json.dumps(exclude)),
        ).lastrowid
        for path in walk(root, exclude, warnings):
            capture = path.lower() in (
                "readme.md",
                "readme.txt",
                "readme.rst",
                "datapackage.json",
                "project-metadata.json",
                "description",
                "citation.cff",
                "pyproject.toml",
            )
            size, digest, data = read_file(root / path, capture)
            db.execute(
                "INSERT INTO files VALUES(?,?,?,?,?)",
                (sid, path, size, digest, FORMATS.get(Path(path).suffix.lower())),
            )
            if capture:
                try:
                    if data is None:
                        raise ValueError("metadata exceeds size limit")
                    facts = list(extract(path, data))
                    db.executemany(
                        "INSERT INTO evidence VALUES(?,?,?,?,?,?,?)",
                        [(sid, s, f, v, path, loc, r) for s, f, v, loc, r in facts],
                    )
                except ValueError as exc:
                    warnings.append(f"{path} metadata ignored ({exc})")
        reconcile(db, sid)
        if package_root:
            from .documents import package_fields

            package_fields(db, sid)
        manifest = hashlib.sha256()
        for row in db.execute(
            "SELECT path,sha256 FROM files WHERE snapshot=? ORDER BY path", (sid,)
        ):
            manifest.update(json.dumps(tuple(row)).encode())
        db.execute(
            "UPDATE snapshot SET digest=? WHERE id=?", (manifest.hexdigest(), sid)
        )
        return {**summary(db), "skipped_or_warned": warnings}


def summary(db):
    snap = current(db)
    sid = snap["id"]
    choices = {k: [] for k in FIELDS}
    for key, value in db.execute(
        "SELECT field,value FROM evidence WHERE snapshot=? AND subject='./' ORDER BY path",
        (sid,),
    ):
        if value not in choices[key]:
            choices[key].append(value)
    decisions = dict(
        db.execute("SELECT field,value FROM decisions WHERE snapshot=?", (sid,))
    )
    fields = {k: v[0] for k, v in choices.items() if len(v) == 1}
    fields.update(decisions)
    if "datePublished" in fields and not valid_day(fields["datePublished"]):
        del fields["datePublished"]
    issues = [
        k
        for k in FIELDS
        if not fields.get(k) or (k == "datePublished" and not valid_day(fields[k]))
    ]
    count, size = db.execute(
        "SELECT count(*),sum(size) FROM files WHERE snapshot=?", (sid,)
    ).fetchone()
    if not count:
        issues.append("empty payload")
    if not snap["approved"]:
        issues.append("approval")
    return {
        "snapshot": sid,
        "digest": snap["digest"],
        "files": count,
        "bytes": size or 0,
        "candidates": choices,
        "citations": [
            dict(row)
            for row in db.execute(
                "SELECT e.subject,e.field,e.value,e.path,e.location,e.rule,f.sha256 FROM evidence e JOIN files f ON e.snapshot=f.snapshot AND e.path=f.path WHERE e.snapshot=? ORDER BY e.path,e.location",
                (sid,),
            )
        ],
        "overrides": decisions,
        "fields": fields,
        "required": issues,
    }


def review(db, changes, approve):
    with db:
        sid = current(db)["id"]
        for item in changes:
            key, sep, value = item.partition("=")
            if key not in FIELDS or not sep or not value.strip():
                raise ValueError(
                    "Expected name, description, license or datePublished followed by =value"
                )
            db.execute(
                "INSERT OR REPLACE INTO decisions VALUES(?,?,?)",
                (sid, key, value.strip()),
            )
            db.execute("UPDATE snapshot SET approved=0 WHERE id=?", (sid,))
        result = summary(db)
        if approve and result["required"] == ["approval"]:
            db.execute("UPDATE snapshot SET approved=1 WHERE id=?", (sid,))
        return summary(db)
