"""Conservative text-only checks. Never execute assertions or resolve external paths."""

import re
from decimal import Decimal, InvalidOperation
from pathlib import PurePosixPath

NUM = r"[+−-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?"
UNITS = r"°C|°F|%|km/h|m/s|km|cm|mm|mg|kg|µg|µm|ms|Hz|kHz|MHz|MPa|Pa|mL|m|g|s|h|K|L|days?|years?|hours?|seconds?"
SPAN = re.compile(rf"(?<![\w.])({NUM})(?!\d|\.\d)(?:\s*({UNITS})(?!\w)|(?!\w))")


def quantities(text):
    result = []
    for m in SPAN.finditer(text):
        left = text[: m.start()]
        if re.search(
            r"(?:\b(?:fig(?:ure)?|table|chapter|section|version|appendix|eq(?:uation)?)\.?\s*|\[|/|\w[-_])$",
            left,
            re.I,
        ):
            continue
        if re.match(r"\.\w|/\w", text[m.end() :]):
            continue
        if not m[2] and re.fullmatch(r"(?:19|20)\d\d", m[1]):
            continue
        result.append(
            dict(text=m[0], value=m[1], unit=m[2], start=m.start(), end=m.end())
        )
    return result


def artifact_index(paths):
    index = {}
    for path in sorted(paths):
        file = PurePosixPath(path)
        key = re.fullmatch(r"(fig(?:ure)?|table)[-_ ]?(\d+[a-z]?)", file.stem.lower())
        if key and file.suffix.lower() in {
            ".csv",
            ".tsv",
            ".png",
            ".pdf",
            ".svg",
            ".jpg",
            ".jpeg",
            ".xlsx",
        }:
            index.setdefault(
                ("table" if key[1] == "table" else "figure") + key[2], []
            ).append(path)
    return index


def suggest(ref, index):
    if ref["status"] != "unresolved":
        return None
    key = re.sub(r"^fig(?:ure)?\b", "figure", ref["reference"].lower())
    options = index.get(re.sub(r"[. ]", "", key), [])
    return options[0] if len(options) == 1 else None


# Only a direct scalar equality with a single literal is comparable.
CHECK = re.compile(
    rf"""assert\s+(?:float|int)\(Path\((['"])([^'"]+)\1\)\.read_text\(\)\)\s*==\s*({NUM})(?:\s*#\s*unit\s*=\s*({UNITS}))?\s*"""
)


def relation(text, assertion, raw):
    m = CHECK.fullmatch(assertion.strip())
    if not m:
        return "insufficient"
    if m[2] != raw:
        return "unrelated"
    q = quantities(text)
    if (
        len(q) != 1
        or q[0]["unit"] != m[4]
        or re.search(
            r"\b(?:not|no|about|approximately|roughly|than|between|least|most|over|under|around|nearly|below|above|from|to|within|expected|hypothes\w+)\b|[<>±~≈–]",
            text,
            re.I,
        )
    ):
        return "insufficient"
    if not re.search(
        r"\b(?:mean|total|count|temperature|mass|distance|speed|duration|value|score|pressure|length|height|volume|rate)\s+(?:(?:was|of|is|equal to)\s+|=\s*)?$",
        text[: q[0]["start"]],
        re.I,
    ):
        return "insufficient"
    if re.search(r"[,\d]\d*,\d|\d[–-]\d|\d\s*(?:to|or)\s*\d", text):
        return "insufficient"
    try:
        return (
            "supports"
            if Decimal(m[3].replace("−", "-"))
            == Decimal(q[0]["value"].replace("−", "-"))
            else "contradicts"
        )
    except InvalidOperation:
        return "insufficient"
