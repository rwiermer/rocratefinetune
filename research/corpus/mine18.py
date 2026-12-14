"""Section-aware weak labelling from the Europe PMC JATS full text."""

import collections
import hashlib
import json
import random
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from research.corpus.mine17 import norm, sha
from research.paths import DATA


def plain(node):
    return " ".join("".join(node.itertext()).split()) if node is not None else ""


def grams(s):
    w = norm(s).split()
    return {tuple(w[i : i + 9]) for i in range(len(w) - 8)}


def classify(section, s):
    def has(p):
        return re.search(p, s, re.I)

    outcome = has(
        r"\b(?:higher|lower|increas\w*|decreas\w*|correlat\w*|differ(?:ed|ences?|s)?|significant\w*|outperform\w*|associat\w*|exceeded|reduced|greater|less|more|improved|showed|indicated|found|observed|revealed|varied|ranged|most|strongest|lowest|highest)\b|\d\s*%"
    )
    if has(
        r"\b(?:we (?:hypothesi[zs]ed?|expected?|predict(?:ed)? that|postulated|anticipated)|our (?:first |second )?hypothesis (?:was|is)|we (?:aimed|sought) to test whether|we asked whether)\b"
    ) and not has(r"confirmed|supported|rejected"):
        return "hypothesis", "prediction"
    if (
        section in ("discussion", "introduction")
        and has(
            r"\b(?:previous|earlier|prior|other|past|published) (?:work|research|studies|reports?|analyses)|\bet al\. (?:found|showed|reported|observed|demonstrated)"
        )
        and not has(r"\b(?:our|we|this study)\b")
    ):
        return "background", "prior_result" if outcome else "context"
    if (
        section == "methods"
        and has(
            r"\b(?:used|estimated|measured|defined|calculated|collected|conducted|performed|assessed|computed|selected|included|applied|excluded|considered|classified|tested|set at|determined|analysed|analyzed)\b"
        )
        and not has(r"\b(?:we found|our results|we observed)\b")
    ):
        return "method", "method_with_result_cues" if outcome or has(
            r"\d"
        ) else "procedure"
    if (
        section in ("results", "discussion")
        and outcome
        and not has(
            r"\b(?:may|might|could|would|should|future|previous|other studies|et al|aimed|to assess|to determine|we used|we measured|we calculated)\b"
        )
        and has(
            r"\b(?:was|were|had|showed|revealed|ranged|we found|we observed|our results|our study|we find|we show|increased|decreased|varied|improved|exceeded|outperformed|indicated)\b"
        )
    ):
        return "finding", "reported"
    if (
        section == "introduction"
        and outcome
        and has(
            r"\b(?:has been|have been|are known|is known|can be|research suggests|evidence suggests|studies have)\b"
        )
    ):
        return "background", "prior_result"


def extract(path, topic):
    raw = path.read_bytes()
    doc = ET.fromstring(raw)
    meta = doc.find("./front/article-meta")
    if doc.get("article-type") != "research-article" or meta is None:
        return
    lic = meta.find("permissions/license")
    if lic is None or "creativecommons.org/licenses/by/4.0" not in ET.tostring(
        lic, encoding="unicode"
    ):
        return
    doi = meta.findtext("article-id[@pub-id-type='doi']", "").lower()
    title = plain(meta.find("title-group/article-title"))
    if not doi or re.search(
        "virus|infection|vaccine|pathogen|malaria|covid|dengue|hiv|bacteri|microb|genom|weapon|exploit",
        title,
        re.I,
    ):
        return
    authors = [
        " ".join([n.findtext("given-names", ""), n.findtext("surname", "")]).strip()
        for n in meta.findall("./contrib-group/contrib/name")
    ]
    if not authors:
        return
    source = dict(
        pmcid=path.stem,
        doi=doi,
        title=title,
        authors=authors,
        copyright=plain(meta.find("permissions/copyright-statement")),
        license="https://creativecommons.org/licenses/by/4.0/",
        topic=topic,
        xml_sha256=hashlib.sha256(raw).hexdigest(),
        url="https://www.ebi.ac.uk/europepmc/webservices/rest/"
        + path.stem
        + "/fullTextXML",
    )
    rows = []
    for j, sec in enumerate(doc.findall("./body/sec")):
        heading = plain(sec.find("title"))
        section = next(
            (
                k
                for k, p in [
                    ("results", "results|findings"),
                    ("discussion", "discussion|conclusion"),
                    ("methods", "method|materials|study design"),
                    ("introduction", "introduction|background"),
                ]
                if re.search(p, heading, re.I)
            ),
            None,
        )
        if not section:
            continue
        for i, node in enumerate(sec.findall(".//p")):
            if (
                node.find(".//table-wrap") is not None
                or node.find(".//fig") is not None
            ):
                continue
            for x in node.findall(".//xref[@ref-type='bibr']"):
                if x.text and x.text.isdigit():
                    x.text = " [" + x.text + "]"
            for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", plain(node)):
                if (
                    not 10 <= len(s.split()) <= 43
                    or len(s) > 310
                    or not s.endswith(".")
                    or re.search(
                        r"@|https?:|<\||\b(?:infection|virus|vaccine|malaria|dengue|bacteria|PCR|pathogen|DNA|mutant|weapon|HIV|COVID|exploit)\w*\b",
                        s,
                        re.I,
                    )
                ):
                    continue
                label = classify(section, s)
                if label:
                    rows.append(
                        dict(
                            pmcid=path.stem,
                            section=section,
                            heading=heading,
                            section_index=j,
                            paragraph_index=i,
                            text=s,
                            sha256=sha(s),
                            role=label[0],
                            cue=label[1],
                            hard_negative=label[1]
                            in ("prior_result", "method_with_result_cues"),
                        )
                    )
    return source, rows


def build(folder):
    prior = [
        json.loads(s)
        for s in (DATA / "evidence/passages.jsonl").read_text().splitlines()
    ]
    dois = {r["doi"] for r in prior}
    seen = set().union(*(grams(r["text"]) for r in prior))
    titles = set()
    topics = {
        r["pmcid"]: p.stem
        for p in sorted(folder.glob("*.json"))
        if p.name != "manifest.json"
        for r in json.loads(p.read_bytes())["resultList"]["result"]
        if r.get("pmcid")
    }
    if (folder / "manifest.json").exists():
        topics = {
            r["pmcid"]: r["topic"]
            for r in json.loads((folder / "manifest.json").read_bytes())
        }
    sources = []
    allrows = []
    rng = random.Random(1801)
    for path in sorted(folder.glob("PMC*.xml")):
        data = extract(path, topics[path.stem])
        if not data or sum(a["topic"] == topics[path.stem] for a in sources) >= 9:
            continue
        src, rows = data
        if src["doi"] in dois or norm(src["title"]) in titles:
            continue
        random.Random(path.stem).shuffle(rows)
        rows.sort(
            key=lambda r: (not r["hard_negative"], r["section"] == "introduction")
        )
        chosen = []
        counts = collections.Counter()
        local = set()
        for r in rows:
            g = grams(r["text"])
            if (
                not g
                or g & seen
                or g & local
                or counts[r["role"]]
                >= dict(finding=9, background=4, method=5, hypothesis=4)[r["role"]]
            ):
                continue
            chosen.append(r)
            counts[r["role"]] += 1
            local.update(g)
        if not counts["finding"]:
            continue
        seen.update(local)
        titles.add(norm(src["title"]))
        dois.add(src["doi"])
        sources.append(src)
        allrows.extend(chosen)
    rng.shuffle(sources)
    hypotheses = {r["pmcid"] for r in allrows if r["role"] == "hypothesis"}
    sources.sort(key=lambda r: r["pmcid"] not in hypotheses)
    for i, src in enumerate(sources):
        src["split"] = "test" if i % 7 == 0 else "dev" if i % 7 == 1 else "train"
    splits = {s["pmcid"]: s["split"] for s in sources}
    for r in allrows:
        r["split"] = splits[r["pmcid"]]
    print(
        len(sources),
        len(allrows),
        collections.Counter(r["section"] for r in allrows),
        collections.Counter((r["split"], r["role"]) for r in allrows),
        collections.Counter(r["cue"] for r in allrows),
    )
    (DATA / "articles/sources.json").write_text(
        json.dumps(sources, indent=2, ensure_ascii=False)
    )
    (DATA / "articles/sentences.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in allrows)
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
