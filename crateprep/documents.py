"""Small, conservative document readers. All spans use one-based line numbers."""

import html
import json
import re

INTRO = {
    "overview",
    "summary",
    "introduction",
    "about",
    "abstract",
    "project overview",
    "project info",
    "description",
}
SECTIONS = INTRO | {
    "usage",
    "install",
    "installation",
    "setup",
    "dependencies",
    "license",
    "contributing",
    "examples",
    "quick start",
    "requirements",
    "getting started",
    "documentation",
    "contents",
    "table of contents",
    "readme",
    "data sources",
}


def title_text(text):
    text = re.sub(r"<[^>\n]{1,2048}>", "", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\s+#+\s*$", "", text)
    return html.unescape(text.strip(" *`\t")).strip()


def blocks(lines):
    """Emit headings and paragraphs, skipping fenced examples and decoration."""
    i = 0
    if lines and lines[0].strip() == "---":
        end = next(
            (k for k in range(1, len(lines)) if lines[k].strip() in ("---", "...")),
            None,
        )
        if end is None:
            return
        i = end + 1
    while i < len(lines):
        start = i
        line = lines[i].strip()
        i += 1
        if not html.unescape(line).strip():
            continue
        if line.startswith(("~~~", "```")):
            while i < len(lines) and not lines[i].strip().startswith(line[:3]):
                i += 1
            i += 1
            continue
        if line.startswith("<!--"):
            while "-->" not in lines[i - 1] and i < len(lines):
                i += 1
            continue
        if line.startswith(".. "):
            while i < len(lines) and lines[i].startswith((" ", "\t")):
                i += 1
            continue
        if re.fullmatch(r"[=~-]{3,}", line):
            continue
        heading = re.match(r"^(#{1,6})\s+(.+)", line)
        if heading:
            yield "heading", title_text(heading[2]), start, i
            continue
        if i < len(lines) and re.fullmatch(r"(?:={3,}|-{3,}|~{3,})", lines[i].strip()):
            i += 1
            yield "heading", title_text(line), start, i
            continue
        if line.startswith(("<", "[!", "![")):
            if line.startswith("[!") and "](" not in line:
                while (
                    i < len(lines)
                    and lines[i].strip()
                    and not lines[i].startswith(("#", "[!", "<!--"))
                ):
                    final = "](" in lines[i]
                    i += 1
                    if final:
                        break
            continue
        if line.startswith(("- ", "* ", ">", "|", "$ ", "::")) or lines[
            start
        ].startswith(("    ", "\t")):
            continue
        while (
            i < len(lines)
            and lines[i].strip()
            and not lines[i]
            .lstrip()
            .startswith(("#", "<", "[!", "![", "~~~", "```", ".. "))
        ):
            i += 1
        value = " ".join(lines[start:i]).strip()
        yield "paragraph", value, start, i


def readme(text):
    found = False
    for kind, value, start, end in blocks(text.splitlines()[:300]):
        if kind == "heading":
            label = value.casefold().rstrip(":")
            if label in INTRO:
                continue
            if found or label in SECTIONS:
                break
            if not value or len(value) > 200:
                continue
            yield "./", "name", value, f"L{start + 1}", "readme-heading"
            found = True
            continue
        if (
            value.lstrip("*_")
            .casefold()
            .startswith(
                (
                    "note:",
                    "warning:",
                    "you can preview",
                    "see also",
                    "click here",
                    "build status",
                    "http://",
                    "https://",
                )
            )
        ):
            continue
        if re.match(
            r"^(?:pip install|npm install|git clone|python -m|conda install|make )",
            value,
            re.IGNORECASE,
        ):
            break
        if re.fullmatch(
            r"[A-Za-z]{3,9}\s+\d{1,2}(?:\s*[-–]\s*\d{1,2})?,?\s+\d{4}", value
        ):
            continue
        if re.match(
            r"^(?:copyright\b|all rights reserved|spdx-license-identifier:|license:|author:|version:|\[.*?\]:\s*https?://)",
            value,
            re.IGNORECASE,
        ):
            continue
        if not found:
            # Infer only from a linked subject followed by a definitional verb.
            linked = re.match(
                r"^(?:The )?\[([^\]]{2,100})\]\(https?://[^)]+\) (?:is|provides|contains) ",
                value,
            )
            if linked and linked[1].casefold() not in (
                "this",
                "here",
                "link",
                "download",
            ):
                yield "./", "name", linked[1], f"L{start + 1}", "linked-subject"
            elif len(value.split()) < 5:
                continue
        if len(value) > 3000 or not any(c.isalpha() for c in html.unescape(value)):
            break
        yield "./", "description", value, f"L{start + 1}-{end}", "readme-paragraph"
        break


def r_fields(path, text):
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        start = i
        key, sep, value = lines[i].partition(":")
        i += 1
        if not sep or key not in (
            "Package",
            "Title",
            "Version",
            "License",
            "Description",
        ):
            continue
        parts = [value.strip()]
        while i < len(lines) and lines[i].startswith((" ", "\t")):
            parts.append(lines[i].strip())
            i += 1
        value = " ".join(parts).strip()
        if value:
            yield path, key, value, f"L{start + 1}-{i}", "r-package"


def datapackage(path, text):
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("expected data package object")  # noqa: TRY004
    for key in ("title", "name", "description"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            yield path, key, value.strip(), "/" + key, "data-package"


def reconcile(db, sid):
    """Keep alternatives as source evidence. Do not copy software rights or dates."""
    rows = list(
        db.execute(
            "SELECT subject,field,value,path,location,rule FROM evidence WHERE snapshot=? ORDER BY path",
            (sid,),
        )
    )
    by_key = {(r["subject"], r["field"]): r for r in rows}

    def promote(row, key):
        db.execute(
            "INSERT INTO evidence VALUES(?,?,?,?,?,?,?)",
            (
                sid,
                "./",
                key,
                row["value"],
                row["path"],
                row["location"],
                row["rule"] + "-proposal",
            ),
        )

    names = {
        r["value"].casefold()
        for r in rows
        if r["subject"] == "./" and r["field"] == "name"
    }
    if not names:
        title = by_key.get(("datapackage.json", "title")) or by_key.get(
            ("datapackage.json", "name")
        )
        if title:
            promote(title, "name")
    description = by_key.get(("datapackage.json", "description"))
    package = by_key.get(("DESCRIPTION", "Package"))
    if not description and package and names == {package["value"].casefold()}:
        description = by_key.get(("DESCRIPTION", "Description"))
    if description:
        # Preserve less specific prose for inspection, including original source lines.
        db.execute(
            "UPDATE evidence SET subject=path WHERE snapshot=? AND rule='readme-paragraph'",
            (sid,),
        )
        promote(description, "description")


def package_fields(db, sid):
    """Opt-in identity for crates whose research object is the R package itself."""
    records = list(
        db.execute(
            "SELECT field,value,path,location FROM evidence WHERE snapshot=? AND path='DESCRIPTION' AND rule='r-package' AND field IN ('Package','Description')",
            (sid,),
        )
    )
    if sum(r[0] == "Package" for r in records) != 1 or len(records) > 2:
        raise ValueError("Expected one root R package declaration")
    for key, value, path, location in records:
        field = {"Package": "name", "Description": "description"}[key]
        db.execute(
            "UPDATE evidence SET subject=path WHERE snapshot=? AND subject='./' AND field=?",
            (sid, field),
        )
        db.execute(
            "INSERT INTO evidence VALUES(?,?,?,?,?,?,?)",
            (sid, "./", field, value, path, location, "explicit-package-root"),
        )
