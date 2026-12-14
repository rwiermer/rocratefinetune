"""Small, source-diverse evidence packets. Never run notebooks or scripts."""

import hashlib
import json
import re
from pathlib import Path

from .core import current
from .relations import LIMIT


def categories(path):
    p = Path(path)
    name = p.name.lower()
    if name.startswith("readme") or name == "methods.md":
        return "documentation"
    if name in (
        "description",
        "citation.cff",
        "pyproject.toml",
        "datapackage.json",
        "codemeta.json",
        "package.json",
    ):
        return "manifest"
    if p.suffix.lower() == ".ipynb":
        return "notebook"
    if p.suffix.lower() in (".r", ".py", ".jl"):
        return "script"
    if p.suffix.lower() in (".rmd", ".qmd", ".tex", ".rd", ".bib") or name in (
        "abstract.md",
        "paper.md",
        "manuscript.md",
        "abstract.txt",
    ):
        return "publication"


def lines(path, raw):
    text = raw.decode("utf-8-sig", errors="replace")
    if categories(path) == "notebook":
        obj = json.loads(text)
        for i, c in enumerate(obj.get("cells", []), 1):
            if c.get("cell_type") not in ("markdown", "code"):
                continue
            for n, s in enumerate("".join(c.get("source", [])).splitlines(), 1):
                yield f"cell{i}:L{n}", s
    else:
        for i, s in enumerate(text.splitlines(), 1):
            yield f"L{i}", s


def retrieve(db):
    snap = current(db)
    rows = db.execute(
        "SELECT path,size,sha256 FROM files WHERE snapshot=? ORDER BY length(path),path",
        (snap["id"],),
    )
    buckets = {}
    skipped = []
    counts = {}
    for path, size, h in rows:
        k = categories(path)
        if not k:
            continue
        if size > LIMIT or counts.get(k, 0) >= 60:
            skipped.append(path)
            continue
        counts[k] = counts.get(k, 0) + 1
        src = Path(snap["source"]) / path
        if src.resolve() != src:
            raise ValueError("Rescan changed path")
        with src.open("rb") as f:
            raw = f.read(LIMIT + 1)
        if hashlib.sha256(raw).hexdigest() != h:
            raise ValueError("Rescan changed source " + path)
        candidates = []
        try:
            for loc, line in lines(path, raw):
                t = line.strip()
                if not 12 <= len(t) <= 1200 or re.search(
                    r"(?i)https?://|@|password|token\s*=|secret|api[_-]?key|^(!|\[!|<!--)",
                    t,
                ):
                    continue
                if k == "manifest" and not re.search(
                    r'(?i)^(?:["\x27]?(?:title|description|name|abstract|keywords|package)["\x27]?\s*[:=])',
                    t,
                ):
                    continue
                score = 2 if "/" not in path else 0
                if re.search(
                    r"(?i)^(#{1,3} |title:|description:|abstract:|\\title|\\description)",
                    t,
                ):
                    score += 4
                if re.search(
                    r"(?i)\b(data|model|measurements|results|analysis|observations|study|regression|simulation|survey|methods|classification|glm|lm|read_csv|read\.csv)\b",
                    t,
                ):
                    score += 3
                if k == "script" and score <= 2 and not t.startswith("#"):
                    continue
                candidates.append(
                    (
                        score,
                        {
                            "path": path,
                            "location": loc,
                            "text": t[:178],
                            "sha256": h,
                            "kind": k,
                        },
                    )
                )
                if len(candidates) >= 100:
                    break
        except (ValueError, TypeError, AttributeError, RecursionError):
            skipped.append(path)
            continue
        buckets.setdefault(k, []).extend(sorted(candidates, key=lambda x: -x[0])[:2])
    packet = []
    seen = set()
    for i in range(2):
        for k in ["documentation", "manifest", "publication", "notebook", "script"]:
            for _, e in sorted(buckets.get(k, []), key=lambda x: -x[0]):
                key = e["text"].casefold()
                if key not in seen:
                    packet.append(e)
                    seen.add(key)
                    break
            if len(packet) >= 6:
                return packet, skipped
    return packet, skipped


def pathways(pairs):
    groups = {}
    for p in pairs:
        if p["rules"] == "N":
            continue
        g = groups.setdefault(
            p["source"], {"script": p["source"], "inputs": [], "outputs": []}
        )
        if p["rules"] in ("R", "B"):
            g["inputs"].append(p["target"])
        if p["rules"] in ("W", "B"):
            g["outputs"].append(p["target"])
    return [g for g in groups.values() if g["inputs"] and g["outputs"]]
