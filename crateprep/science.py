"""Extractive claim review for attached documents. No project execution or network."""

from .evidence_checks import quantities, relation, suggest, artifact_index
import hashlib
import re
from pathlib import PurePosixPath as P

from .workflow_checks import content, resolve, test_targets

CUE = re.compile(
    r"\b(?:we (?:found|find|show|observed|conclude|report|estimate|demonstrate)|our (?:results|findings)|results? (?:suggest|show|indicate|confirm)|outperform\w*|performed (?:best|better)|significantly|exceeded|associated with|correlat(?:ed|ion)|higher|lower|increased|decreased|was (?:greater|smaller|better)|strongest|improve[ds]?|p\s*[<=>]\s*0|accuracy (?:was|of)|auc of)\b",
    re.I,
)
REF = re.compile(
    r"\\(?:@ref\(|(?:eq)?ref\{)([\w:.-]+)[)}]|(?:^|\s)@((?:fig|tbl)-[\w.-]+)|\b((?:fig(?:ure)?|table)\.?\s+\d+[a-z]?)\b",
    re.I,
)
FILE = re.compile(
    r"(?<![\w/])((?:[\w.+-]+/)*[\w.+-]+\.(?:csv|tsv|png|jpe?g|svg|pdf|parquet|xlsx|json|txt|rds|h5|nc|tiff?))\b",
    re.I,
)
NUMBER = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?:e[+-]?\d+)?(?!\w)", re.I)
METHOD = [
    (
        r"\b(?:random(?:ly|ized)?|stochastic|bootstrap|permutation|monte carlo)\b",
        r"\b(?:set\.seed|seed|random_state)\b",
        "Record the seed, random generator and number of replicates.",
    ),
    (
        r"\b(?:exclud\w*|outliers?|filter(?:ed|ing)?)\b",
        r"(?:\d|threshold|cutoff|criteri|because|due to)",
        "State the exclusion criterion and report how many observations were removed.",
    ),
    (
        r"\b(?:train(?:ing)? set|test set|validation set|held[- ]out)\b",
        r"(?:split|partition|assigned to|withhold|withold|folds?|\d+%)",
        "Describe the split rule, grouping and how leakage was prevented.",
    ),
    (
        r"\b(?:imputed?|imputation|missing values?)\b",
        r"\b(?:median|mean|multiple imputation|interpolat\w+|listwise|removed|dropped)\b",
        "Explain how missing observations were treated and why.",
    ),
]


def candidate(text):
    return bool(
        CUE.search(text)
        or REF.search(text)
        or (NUMBER.search(text) and FILE.search(text))
    )


def figure_index(lines):
    anchors = {}
    for i, line in enumerate(lines):
        chunk = re.match(
            r"^\s*[\x60~]{3,}\s*\{(?:r|python|julia),?\s+([\w.-]+)", line, re.I
        )
        if chunk:
            block = []
            for body in lines[i + 1 : i + 51]:
                if re.match(r"^\s*[\x60~]{3,}", body):
                    break
                block.append(body)
            for prefix in ("fig:", "tab:", ""):
                anchors[prefix + chunk[1]] = (i + 1, block)
        for tag in re.findall(r"\\label\{([\w:.-]+)\}|\{#([\w:.-]+)", line):
            anchors[tag[0] or tag[1]] = (i + 1, lines[max(0, i - 4) : i + 1])
        heading = re.match(r"^#{1,6}\s+(figure|table)\s+(\d+)\b", line, re.I)
        if heading:
            anchors[heading[1].lower() + heading[2]] = (i + 1, [])
    return anchors


def links(text, path, anchors, paths):
    records = []

    def record(label, raw, anchor=None):
        target = None
        if raw:
            matches = resolve(raw, str(P(path).parent), paths)
            state = (
                "missing"
                if not matches
                else "ambiguous"
                if len(matches) > 1
                else "attached"
            )
            if len(matches) == 1:
                target = next(iter(matches))
        else:
            state = "definition" if anchor else "unresolved"
        r = dict(
            reference=label,
            requested=raw,
            path=target,
            status=state,
            definition_line=anchor,
        )
        if r not in records:
            records.append(r)

    for raw in FILE.findall(text)[:10]:
        record(raw, raw)
    for match in list(REF.finditer(text))[:10]:
        key = next(x for x in match.groups() if x)
        ident = re.sub(
            r"^(fig(?:ure)?|table)\.?\s+(\d+)",
            lambda m: ("table" if m[1].lower() == "table" else "figure") + m[2],
            key,
            flags=re.I,
        )
        loc, block = anchors.get(ident, (None, []))
        targets = []
        for line in block:
            if not re.search(
                r"includegraphics|include_graphics|read[._](?:csv|table)|!\[", line
            ):
                continue
            here = re.search(r"here\(([^)]*)\)", line)
            if here:
                parts = re.findall(r"""['"]([^'"]+)['"]""", here[1])
                if parts and FILE.search(parts[-1]):
                    targets.append("/".join(parts))
            else:
                targets.extend(FILE.findall(line))
        for raw in targets[:5] or [None]:
            record(key, raw, loc)
    return records


def documents(folder, paths, warnings, pdf):
    def priority(path):
        return (
            not bool(
                re.search(r"readme|paper|article|manuscript|results|report", path, re.I)
            ),
            path.count("/"),
            path,
        )

    selected = [
        p
        for p in sorted(paths, key=priority)
        if P(p).suffix.lower()
        in (".md", ".rst", ".rmd", ".qmd", ".tex", ".adoc", ".pdf")
        or P(p).name.lower() in ("readme", "readme.txt", "results.txt", "abstract.txt")
    ]
    if len(selected) > 48:
        warnings.append("Only the first 48 prioritized documents were scanned.")
    for path in selected[:48]:
        f = folder / path
        if path.lower().endswith(".pdf"):
            if not pdf:
                warnings.append("PDF skipped without --pdf: " + path)
                continue
            if f.stat().st_size > 10000000:
                warnings.append("PDF too large: " + path)
                continue
            try:
                from pypdf import PdfReader

                reader = PdfReader(f)
                if len(reader.pages) > 25:
                    warnings.append("PDF limited to 25 pages: " + path)
                for page, item in enumerate(reader.pages[:25], 1):
                    yield path, page, (item.extract_text() or "")[:32000].splitlines()
            except Exception:
                warnings.append("PDF unreadable or optional pypdf unavailable: " + path)
        else:
            if f.stat().st_size > 262144:
                warnings.append("Truncated: " + path)
            yield path, None, content(folder, path, 262144).splitlines()


def prose(lines):
    fenced = False
    results_level = 0
    front = bool(
        lines
        and lines[0].strip() == "---"
        and any(v.strip() in ("---", "...") for v in lines[1:120])
    )
    for n, line in enumerate(lines, 1):
        s = line.strip()
        if front:
            if n > 1 and s in ("---", "..."):
                front = False
            continue
        if s.startswith((chr(96) * 3, "~~~")):
            fenced = not fenced
            continue
        heading = re.match(r"^(#{1,6})\s+(.+)", s)
        if heading and not fenced:
            depth = len(heading[1])
            if re.match(
                r"^(?:[0-9.]+\s+)?(?:results|findings|conclusions)\b", heading[2], re.I
            ):
                results_level = depth
            elif depth <= results_level:
                results_level = 0
        if (
            fenced
            or (len(s) < 25 and not (NUMBER.search(s) and candidate(s)))
            or len(s) > 4000
            or s.startswith(
                ("#", "%", "\\label", "\\includegraphics", "<!--", "|", "![")
            )
        ):
            continue
        yield n, s, bool(results_level)


def extract(folder, files, model=None, pdf=False):
    paths = set(files.values())
    index = artifact_index(paths)
    role_adapter = None
    candidates = []
    methods = []
    warnings = []
    scanned = []
    tests = {}
    sources = {}
    for p in sorted(paths):
        if p.endswith(".py") and (
            P(p).name.startswith("test_") or p.endswith("_test.py")
        ):
            if len(tests) >= 60:
                break
            sources[p] = content(folder, p).splitlines()
            tests[p] = test_targets(chr(10).join(sources[p]))
    for path, page, lines in documents(folder, paths, warnings, pdf):
        if path not in scanned:
            scanned.append(path)
        anchors = figure_index(lines)
        for n, text, in_results in prose(lines):
            source = dict(path=path, page=page, line=n, quote=text)
            for pattern, detail, advice in METHOD:
                if (
                    len(methods) < 32
                    and re.search(pattern, text, re.I)
                    and not re.search(detail, text, re.I)
                ):
                    methods.append(dict(**source, suggestion=advice))
            if not candidate(text) and not in_results:
                continue
            if len(candidates) >= 200:
                break
            key = hashlib.sha256(f"{path}|{page}|{n}|{text}".encode()).hexdigest()[:20]
            refs = links(text, path, anchors, paths)
            for ref in refs:
                if suggestion := suggest(ref, index):
                    ref["suggested_path"] = suggestion
            assertions = []
            for t, items in tests.items():
                for raw, ln in items:
                    targets = resolve(raw, str(P(t).parent), paths)
                    if len(targets) != 1:
                        continue
                    target = next(iter(targets))
                    if any(x["path"] == target for x in refs):
                        assertion = sources[t][ln - 1][:500]
                        shared = sorted(
                            set(NUMBER.findall(text)) & set(NUMBER.findall(assertion))
                        )
                        assertions.append(
                            dict(
                                test=t,
                                line=ln,
                                output=target,
                                excerpt=assertion,
                                shared_literals=shared,
                                relation=relation(text, assertion, raw)
                                if len({r["path"] for r in refs}) == 1
                                else "insufficient",
                            )
                        )
            guidance = []
            if not refs:
                guidance.append(
                    "Cite the exact figure, table or result file supporting this statement."
                )
            if any(r["status"] == "missing" for r in refs):
                guidance.append(
                    "Attach the referenced file or document the command that regenerates it."
                )
            if any(
                r["status"] in ("definition", "unresolved", "ambiguous") for r in refs
            ):
                guidance.append(
                    "Resolve the reference to a specific artifact or executable rendering step."
                )
            if not assertions:
                guidance.append(
                    "Specify the expected observation and an acceptance rule for this finding."
                )
            else:
                guidance.append(
                    "Check whether the assertion measures the stated quantity and uses an appropriate tolerance."
                )
            candidates.append(
                dict(
                    **source,
                    id=key,
                    links=refs,
                    quantities=quantities(text),
                    assertions=assertions[:10],
                    guidance=guidance,
                    signal="wording"
                    if CUE.search(text)
                    else "reference"
                    if candidate(text)
                    else "section",
                )
            )
        if len(candidates) >= 200:
            warnings.append("Candidate limit reached.")
            break
    if model is not None and candidates:
        from .claim_model import classify

        batch = sorted(candidates, key=lambda c: c["signal"] != "wording")[:24]
        for c, score in zip(batch, classify(model, [c["quote"] for c in batch])):
            c["model_preference"] = score
        from .evidence_adapter import SUPPORTED, predict

        if getattr(model, "digest", None) in SUPPORTED:
            from pathlib import Path

            role_adapter = dict(
                version="0.18",
                sha256=hashlib.sha256(
                    Path(__file__).with_name("roles.safetensors").read_bytes()
                ).hexdigest(),
            )
            for c, probs in zip(
                batch, predict(model, [c["quote"] for c in batch]), strict=True
            ):
                c["role_scores"] = probs
                c["role"] = max(probs, key=probs.get)
                c["disagreement"] = (c["model_preference"] >= 0.5) != (
                    c["role"] == "finding"
                )
        if len(candidates) > 24:
            warnings.append(
                "Local model limited to 24 passages. Other candidates use rules only."
            )
    return dict(
        documents=scanned,
        claims=candidates,
        methods=methods,
        warnings=warnings,
        model=getattr(model, "digest", None),
        role_adapter=role_adapter,
        scope="Candidate excerpts and nearby documentation gaps. A shared file reference does not prove a claim. No project code or tests were executed.",
    )


def review(report, decisions, paths):
    if not isinstance(decisions, dict):
        raise ValueError("Invalid claim decisions")
    ids = {c["id"] for c in report["claims"]}
    for key, v in decisions.items():
        if (
            key not in ids
            or not isinstance(v, dict)
            or set(v) - {"status", "note", "output"}
        ):
            raise ValueError("Unknown claim or edit")
        if v.get("status", "pending") not in (
            "pending",
            "finding",
            "exclude",
            "needs evidence",
        ):
            raise ValueError("Invalid claim status")
        if v.get("output") and v["output"] not in paths:
            raise ValueError("Unknown supporting file")
        if not isinstance(v.get("note", ""), str) or len(v.get("note", "")) > 4000:
            raise ValueError("Keep review notes within 4,000 characters")
    return dict(report, review=decisions)
