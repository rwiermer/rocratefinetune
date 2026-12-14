"""Static, bounded R documentation inspection. No R parsing or execution."""

import re

from .documents import r_fields

UNIT = re.compile(
    r"\b(?:miles per gallon|plants per square meter|kg|cm|mm|g/L|ppm|years|miles|weeks|minutes|pounds|days|inches|percent(?:age)?|grams|hours|seconds|degrees|USD|dollars)\b",
    re.IGNORECASE,
)
ITEM = re.compile(r"\\item\s*\{(?:\\code\{)?([\w.]+)\}\}?\s*\{([^{}]{0,150})")


def inspect_r(root, doc):
    base = root.resolve()
    path = (base / doc).resolve()
    if not path.is_relative_to(base / "man") or path.suffix != ".Rd":
        raise ValueError("Expected man/*.Rd")

    def read(p):
        if not p.resolve().is_relative_to(base):
            raise ValueError("External file")
        with p.open("rb") as f:
            return f.read(128000).decode(errors="replace")

    desc = read(base / "DESCRIPTION")
    meta = {k: v for _, k, v, *_ in r_fields("DESCRIPTION", desc)}
    author = re.search(r"^Author:\s*([^\[<(,\n]+)", desc, re.MULTILINE)
    rd = read(path)
    aliases = re.findall(r"\\(?:alias|name)\{([\w.]+)\}", rd)
    links = sorted(
        {
            f"data/{a}.{ext}"
            for a in aliases
            for ext in ("rda", "RData", "txt", "txt.gz", "csv")
            if (base / f"data/{a}.{ext}").is_file()
        }
    )
    variables = {}
    for m in ITEM.finditer(rd):
        u = UNIT.search(m[2])
        variables[m[1]] = {
            "unit": u[0] if u else None,
            "line": rd.count("\n", 0, m.start()) + 1,
        }
    packet = [{"text": " ".join(rd.split())[:2600], "path": doc, "location": "prefix"}]
    return {
        "orcid": first_orcid(desc),
        "package": meta.get("Package"),
        "version": meta.get("Version"),
        "author": author[1].strip() if author else None,
        "links": links,
        "variables": variables,
        "packet": packet,
    }


def first_orcid(desc):
    """Match only the first Author entry and validate the check digit."""
    match = re.search(
        r"^Author:[^\n\[]+\[[^\]]+\]\s*\(ORCID:\s*<https://orcid.org/([\d-]{18}[\dX])>",
        desc,
        re.MULTILINE,
    )
    if not match:
        return None
    value = match[1]
    if not re.fullmatch(r"(?:[0-9]{4}-){3}[0-9]{3}[0-9X]", value):
        return None
    total = 0
    for ch in value.replace("-", "")[:-1]:
        total = (total + int(ch)) * 2
    return value if "0123456789X"[(12 - total % 11) % 11] == value[-1] else None
