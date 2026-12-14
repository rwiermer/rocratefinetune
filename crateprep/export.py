"""Attached RO-Crate builder and strict local checks for our output subset."""

import json
import tempfile
from pathlib import Path

from .core import (
    FIELDS,
    META,
    SPEC,
    ReviewRequired,
    current,
    read_file,
    summary,
    uri,
    valid_day,
    walk,
)
from .semantic import apply_selected

HASH = "sha256"
DESCRIPTOR = {
    "@id": META,
    "@type": "CreativeWork",
    "about": {"@id": "./"},
    "conformsTo": {"@id": SPEC},
}


def validate(folder):
    errors = []
    try:
        if (folder / META).is_symlink():
            return ["symlinked metadata"]
        doc = json.loads((folder / META).read_text(encoding="utf8"))
        if doc["@context"] != SPEC + "/context":
            errors.append("unexpected context")
        nodes = {item["@id"]: item for item in doc["@graph"]}
        if len(nodes) != len(doc["@graph"]) or nodes.pop(META) != DESCRIPTOR:
            errors.append("invalid descriptor or duplicate IDs")
        from .context import check_context

        errors.extend(check_context(nodes))
        for ident, n in list(nodes.items()):
            if n.get("@type") in (
                "CreateAction",
                "SoftwareApplication",
                "CreativeWork",
                "Person",
                "Organization",
            ) and ident.startswith(
                ("#record-", "https://orcid.org/", "https://doi.org/")
            ):
                if not n.get("name"):
                    errors.append("unnamed contextual entity")
                nodes.pop(ident)
        root = nodes.pop("./")
        if (
            root["@type"] != "Dataset"
            or not all(isinstance(root[f], str) and root[f].strip() for f in FIELDS)
            or not valid_day(root["datePublished"])
        ):
            errors.append("invalid root fields")
        refs = [ref["@id"] for ref in root["hasPart"]]
        if not refs or len(refs) != len(nodes) or set(refs) != set(nodes):
            errors.append("incorrect hasPart")
        skipped = []
        for path in walk(folder, (), skipped):
            node = nodes.pop(uri(path), None)
            if not node:
                errors.append("unexpected file " + path)
                continue
            size, digest, _ = read_file(folder / path)
            if (
                node["@type"] != "File"
                or str(size) != node["contentSize"]
                or digest != node[HASH]
            ):
                errors.append("invalid file record or checksum " + path)
        errors.extend("missing file " + key for key in nodes)
        errors.extend("unexpected path " + path for path in skipped if path != META)
    except (KeyError, ValueError, TypeError, OSError) as exc:
        errors.append("invalid crate: " + str(exc))
    return errors


def build(db, output):
    snap = current(db)
    info = summary(db)
    if info["required"]:
        raise ReviewRequired(", ".join(info["required"]))
    source = Path(snap["source"])
    state = Path(db.execute("PRAGMA database_list").fetchone()[2]).parent
    if (
        output.exists()
        or output.is_symlink()
        or output.is_relative_to(source)
        or output.is_relative_to(state)
    ):
        raise ValueError("Choose a new output directory outside project and state")
    records = {
        row["path"]: row
        for row in db.execute(
            "SELECT * FROM files WHERE snapshot=? ORDER BY path", (snap["id"],)
        )
    }
    if set(walk(source, json.loads(snap["excluded"]), [])) != records.keys():
        raise ReviewRequired("File selection changed. Rescan.")
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        staging = Path(temp) / "release"
        staging.mkdir()
        root = {"@id": "./", "@type": "Dataset", **info["fields"], "hasPart": []}
        graph = [DESCRIPTOR, root]
        for path, row in records.items():
            src = source / path
            if src.resolve(strict=True) != src:
                raise ReviewRequired("Unexpected symlink. Rescan.")
            dst = staging / path
            dst.parent.mkdir(exist_ok=True, parents=True)
            with dst.open("xb") as stream:
                size, digest, _ = read_file(src, dest=stream)
            if digest != row["sha256"]:
                raise ReviewRequired("Changed file: " + path + ". Rescan.")
            node = {
                "@id": uri(path),
                "@type": "File",
                "name": src.name,
                "contentSize": str(size),
                HASH: digest,
            }
            if row["format"]:
                node["encodingFormat"] = row["format"]
            graph.append(node)
            root["hasPart"].append({"@id": uri(path)})
        apply_selected(db, graph)
        doc = {"@context": SPEC + "/context", "@graph": graph}
        (staging / META).write_text(
            json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf8",
        )
        errors = validate(staging)
        if errors:
            raise ValueError(str(errors))
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        staging.rename(output)
    return {"output": str(output), "files": len(records), "snapshot": snap["id"]}
