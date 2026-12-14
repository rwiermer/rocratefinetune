"""Reviewable, scope-preserving author, rights, DOI and workflow candidates."""

import hashlib
import json
import re
from pathlib import Path

from .core import current, uri
from .provenance import executions, plans
from .registry import doi, find, lookup, orcid, person


def yaml_doc(text):
    import yaml

    class Strict(yaml.SafeLoader):
        def compose_node(self, parent, index):
            if self.check_event(yaml.AliasEvent):
                raise ValueError("CFF aliases are unsupported")
            return super().compose_node(parent, index)

        def construct_mapping(self, node, deep=False):
            mapping = super().construct_mapping(node, deep)
            if len(mapping) != len(node.value):
                raise ValueError("Duplicate CFF key")
            return mapping

    try:
        return yaml.load(text, Loader=Strict)
    except yaml.YAMLError as exc:
        raise ValueError("Malformed CFF") from exc


def r_authors(text):
    match = re.search(r"^Author:[ \t]*(.*(?:\n[ \t]+.*)*)", text, re.M)
    if not match:
        return []
    entries = []
    text = re.sub(r"\s+", " ", match[1])[:20000]
    start = depth = 0
    for i, c in enumerate(text):
        if c in "[(<":
            depth += 1
        elif c in "])>":
            depth = max(0, depth - 1)
        elif c == "," and depth == 0:
            entries.append(text[start:i].strip())
            start = i + 1
    entries.append(text[start:].strip())
    result = []
    for entry in entries:
        role = re.search(r"\[([^]]+)\]", entry)
        if role and "aut" not in role[1].replace(" ", "").split(","):
            continue
        name = re.split(r"[<\[(]", entry)[0].strip()
        if not name or "@" in name:
            continue
        tag = re.search(r"orcid.org/([\dX-]+)", entry)
        result.append(person(dict(name=name, orcid=tag[1] if tag else None)))
    return result


def license_hint(text):
    head = text[:1500]
    for pattern, value in [
        (r"MIT License|Permission is hereby granted, free of charge", "MIT"),
        (r"BSD 3-Clause", "BSD-3-Clause"),
        (r"CC0 1.0", "CC0-1.0"),
        (r"Attribution 4.0 International", "CC-BY-4.0"),
        (r"GNU GENERAL PUBLIC LICENSE\s+(?:=+\s+)?_?Version 3", "GPL-3.0"),
    ]:
        if re.search(pattern, head, re.I):
            return value


def collect_context(db, report, cache=None, online=False):
    snap = current(db)
    inv = {
        row["path"]: row
        for row in db.execute(
            "SELECT * FROM files WHERE snapshot=? ORDER BY path", (snap["id"],)
        )
    }
    warnings = []
    candidates = report["proposals"]
    refs = {}
    report["metadata_warnings"] = warnings
    report["doi_records"] = []

    def add(field, value, loc, subject="./", origin="declaration", extra=None):
        evidence = dict(path=path, location=loc, sha256=row["sha256"])
        if extra:
            evidence.update(extra)
        candidates.append(
            dict(
                id=len(candidates) + 1,
                subject=subject,
                field=field,
                value=value,
                evidence=[evidence],
                origin=origin,
            )
        )

    for path, row in inv.items():
        name = path.lower()
        if name not in {
            "citation.cff",
            "description",
            "datapackage.json",
            "readme.md",
            "readme.rst",
            "license",
            "license.md",
            "license.txt",
            "makefile",
            "snakefile",
            "workflow-run.json",
            "trace.txt",
            "trace.tsv",
            "pyproject.toml",
        } and not name.endswith(
            (
                ".nf",
                ".smk",
                ".wdl",
                "/workflow-run.json",
                "/trace.txt",
                "/trace.tsv",
                "/license",
                "/license.md",
                "/license.txt",
            )
        ):
            continue
        if row["size"] > 2000000:
            warnings.append([path, "size limit"])
            continue
        file = Path(snap["source"]) / path
        if file.resolve() != file:
            raise ValueError("Rescan changed path")
        with file.open("rb") as f:
            raw = f.read(2000001)
        if hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError("Rescan changed file")
        text = raw.decode("utf-8-sig", errors="replace")
        try:
            if name == "citation.cff":
                d = yaml_doc(text)
                if not isinstance(d, dict):
                    raise ValueError("CFF object required")
                for obj, loc in [
                    (d, "/"),
                    (d.get("preferred-citation"), "/preferred-citation"),
                ]:
                    if not isinstance(obj, dict):
                        continue
                    authors = []
                    for x in obj.get("authors", []):
                        if isinstance(x, dict) and "name" in x:
                            x = dict(x, type="organization")
                        if p := person(x):
                            authors.append(p)
                        if (
                            isinstance(x, dict)
                            and x.get("orcid")
                            and not orcid(x["orcid"])
                        ):
                            warnings.append(
                                [path, "ORCID ignored after checksum or format failure"]
                            )
                    kind = (
                        "citation"
                        if obj is not d
                        else "datasetCredit"
                        if d.get("type") == "dataset"
                        else "software"
                    )
                    key = doi(obj.get("doi"))
                    for x in obj.get("identifiers", []) or []:
                        if isinstance(x, dict) and x.get("type") == "doi":
                            key = key or doi(x.get("value"))
                    work = dict(
                        name=str(obj.get("title") or path),
                        authors=authors,
                        doi=key,
                        version=str(obj.get("version") or ""),
                        url=str(obj.get("repository-code") or obj.get("url") or ""),
                    )
                    if isinstance(obj.get("license"), str):
                        work["license"] = obj["license"]
                    add(kind, work, loc)
                    if key:
                        refs[key] = (path, loc)
            elif name == "description":
                fields = {
                    k: v.strip()
                    for k, v in re.findall(
                        r"^(Package|License|Title|Version|URL|Repository):[ \t]*(.+)$",
                        text,
                        re.M,
                    )
                }
                if fields.get("Package"):
                    url = re.search(r"https?://[^,\s]+", fields.get("URL", ""))
                    add(
                        "software",
                        dict(
                            name=fields["Package"],
                            authors=r_authors(text) or literal_authors(text),
                            license=fields.get("License"),
                            version=fields.get("Version"),
                            url=url[0] if url else None,
                        ),
                        "Package, Author or Authors@R, License, Version, URL",
                    )
            elif name == "pyproject.toml":
                import tomllib

                d = tomllib.loads(text).get("project", {})
                if d.get("name"):
                    add(
                        "software",
                        dict(
                            name=d["name"],
                            authors=[
                                p for x in d.get("authors", []) if (p := person(x))
                            ],
                            license=d.get("license")
                            if isinstance(d.get("license"), str)
                            else None,
                        ),
                        "project",
                    )
            elif name == "datapackage.json":
                d = json.loads(text)
                for i, item in enumerate(d.get("resources", [])):
                    if not isinstance(item, dict):
                        continue
                    scope = (
                        f"/resources/{i}/licenses"
                        if "licenses" in item
                        else "/licenses"
                    )
                    licenses = item.get("licenses", d.get("licenses", []))
                    target = item.get("path")
                    paths = target if isinstance(target, list) else [target]
                    for dest in paths:
                        if (
                            not isinstance(dest, str)
                            or dest.removeprefix("./") not in inv
                        ):
                            continue
                        if not isinstance(licenses, list) or len(licenses) != 1:
                            continue
                        lic = licenses[0]
                        if isinstance(lic, dict):
                            lic = lic.get("name") or lic.get("path")
                        if isinstance(lic, str) and lic.strip():
                            add("resourceLicense", lic, scope, dest.removeprefix("./"))
            elif Path(name).name.startswith("license"):
                hint = license_hint(text)
                if hint:
                    add(
                        "rightsNotice",
                        dict(
                            name=hint,
                            scope="code"
                            if re.search(r"\b(?:code|software)\b", text[:260], re.I)
                            else "unspecified",
                        ),
                        "L1-20",
                        path,
                        "license-text",
                    )
            elif name.startswith("readme"):
                for n, line in enumerate(text.splitlines(), 1):
                    for key in find(line):
                        refs.setdefault(key, (path, "L" + str(n)))
            elif name.endswith(("workflow-run.json", "trace.txt", "trace.tsv")):
                for loc, data in list(executions(path, text, inv))[:200]:
                    add("execution", data, loc, origin="run-log")
            else:
                for loc, data in list(plans(path, text, inv))[:200]:
                    add("workflow", data, loc, origin="workflow-definition")
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            RecursionError,
            IndexError,
        ) as exc:
            warnings.append(
                [path, "Unsupported or malformed metadata: " + type(exc).__name__]
            )
    for key, (path, loc) in list(refs.items())[:12]:
        row = inv[path]
        try:
            record = lookup(key, cache, online) if cache else None
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
            RecursionError,
        ) as e:
            warnings.append([path, "DOI lookup failed " + key + " " + type(e).__name__])
            record = None
        report["doi_records"].append(
            dict(
                doi=key, path=path, location=loc, provider=record and record["provider"]
            )
        )
        if record:
            add(
                "relatedWork",
                dict(name=record["title"], authors=record["authors"], doi=key),
                loc,
                origin=record["provider"],
                extra={"record_sha256": record["sha256"]},
            )
    if len(refs) > 12:
        warnings.append(["DOI", "limit 12 per scan"])


MULTI = {
    "software",
    "citation",
    "relatedWork",
    "rightsNotice",
    "workflow",
    "execution",
    "datasetCredit",
}


def apply_context(graph, selected):
    nodes = {n["@id"]: n for n in graph}
    root = nodes["./"]

    def put(ident, kind, name):
        if ident not in nodes:
            nodes[ident] = {"@id": ident, "@type": kind, "name": name}
            graph.append(nodes[ident])
        return nodes[ident]

    def link(subject, key, ident):
        ref = {"@id": ident}
        if ref not in subject.setdefault(key, []):
            subject[key].append(ref)

    for p in selected:
        field = p["field"]
        v = p["value"]
        if field == "resourceLicense":
            nodes[uri(p["subject"])]["license"] = v
            continue
        if field not in MULTI:
            continue
        ref = "#record-" + str(p["id"])
        src = uri(p["evidence"][0]["path"] or "./")
        if field == "rightsNotice":
            nodes[src]["description"] = (
                "Detected license text: " + v["name"] + " (scope: " + v["scope"] + ")"
            )
            continue
        if field in ("execution", "workflow"):
            if field == "workflow":
                item = nodes[src]
                item["description"] = "Workflow definition"
                link(root, "mentions", src)
                for f in v["inputs"] + v["outputs"]:
                    link(item, "mentions", uri(f))
                continue
            action = put(ref, "CreateAction", v["name"])
            action["actionStatus"] = "http://schema.org/CompletedActionStatus"
            for k in ("startTime", "endTime", "identifier"):
                if k in v:
                    action[k] = v[k]
            if "instrument" in v:
                action["instrument"] = {"@id": uri(v["instrument"])}
            for f in v["inputs"]:
                link(action, "object", uri(f))
            for f in v["outputs"]:
                link(action, "result", uri(f))
            link(nodes[src], "mentions", ref)
            link(root, "mentions", ref)
            continue
        if field == "datasetCredit":
            item = root
        else:
            ident = "https://doi.org/" + v["doi"] if v.get("doi") else ref
            kind = "CreativeWork"
            if (
                field == "software"
                and v.get("version")
                and re.fullmatch(r"https?://[^\s]+", str(v.get("url")))
            ):
                kind = "SoftwareApplication"
            item = put(ident, kind, v["name"])
            if field == "software":
                item["genre"] = "Software"
                if v.get("version"):
                    item["version"] = str(v["version"])
                if kind == "SoftwareApplication":
                    item["url"] = v["url"]
            link(root, "citation" if field == "citation" else "mentions", ident)
            link(nodes[src], "mentions", ident)
            if v.get("license"):
                item["license"] = v["license"]
        if v.get("doi"):
            item["identifier"] = "https://doi.org/" + v["doi"]
        if field == "relatedWork" and item.get("author"):
            continue
        for i, a in enumerate(v["authors"]):
            pid = a.get("@id", ref + "-author-" + str(i))
            put(pid, a["@type"], a["name"])
            link(item, "author", pid)


def check_context(nodes):
    errors = []
    for n in nodes.values():
        for key in ("author", "citation", "mentions", "instrument", "object", "result"):
            refs = n.get(key, [])
            if not isinstance(refs, list):
                refs = [refs]
            for ref in refs:
                if not isinstance(ref, dict) or ref.get("@id") not in nodes:
                    errors.append("dangling " + key)
        if (
            n.get("@type") == "CreateAction"
            and n.get("actionStatus") != "http://schema.org/CompletedActionStatus"
        ):
            errors.append("invalid execution status")
    return errors


def literal_authors(text):
    """Read only top-level person(...) calls in a literal R author vector."""
    from .paths import parts

    m = re.search(r"^Authors@R:[ \t]*(.*(?:\n[ \t]+.*)*)", text, re.M)
    if not m:
        return []
    value = m[1].strip()
    calls = parts(value[2:]) if value.startswith("c(") else [value]
    out = []

    def quoted(x):
        match = re.fullmatch(r"""(["'])([^"'\\]+)\1""", x.strip())
        return match[2] if match else None

    for call in calls:
        if not call.startswith("person(") or not call.endswith(")"):
            continue
        pos = []
        kw = {}
        for arg in parts(call[7:]):
            if a := re.fullmatch(r"(\w+)\s*=\s*(.+)", arg, re.S):
                kw[a[1]] = a[2]
            else:
                pos.append(arg)
        role = kw.get("role", pos[4] if len(pos) > 4 else "")
        if role and not any(
            quoted(x) == "aut"
            for x in (parts(role[2:]) if role.startswith("c(") else [role])
        ):
            continue
        first = quoted(kw.get("given", pos[0] if pos else ""))
        last = quoted(kw.get("family", pos[1] if len(pos) > 1 else ""))
        if not first or not last:
            continue
        oid = re.search(r"""\bORCID\s*=\s*["']([^"']+)["']""", kw.get("comment", ""))
        out.append(
            person(dict(given=first, family=last, orcid=oid[1] if oid else None))
        )
    return out
