"""Build weak labels from title phrases in DataCite catalogue metadata."""

import html
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from cratebench.learn import digest
from research.paths import DATA

TOPICS = json.loads((DATA / "topics.json").read_text())
METHODS = {
    "classification": r"\b(?:binary|multi[- ]?class|image|text|document|sentiment|object|supervised|land cover|multi[- ]?label) classification\b|\bclassification (?:of |task|dataset|model|algorithm)",
    "regression": r"\b(?:linear|nonlinear|multiple|lasso|bayesian|quantile|ridge|polynomial|logistic) regression\b|\bregression (?:analysis|models?|task)\b",
    "clustering": r"\b(?:cluster analysis|(?:hierarchical|document|image|time series|k[- ]?means|graph|spatial) clustering|clustering (?:of |analysis|algorithm))",
    "field observation": r"\b(?:field (?:observations?|measurements?|survey)|tree census|weather stations?|traffic counts?|telescope observations?|oceanographic observations?)\b",
    "simulation": r"\b(?:simulations?|simulated|monte carlo|finite element analysis)\b",
    "trend analysis": r"\b(?:trends? (?:in|of|analysis)|(?:temperature|mortality|precipitation) trends)\b",
    "index calculation": r"\b(?:calculation of (?:an |the )?index|index (?:calculation|construction|estimation|computation)|calculating indices)\b",
    "data compilation": r"\b(?:compiled from|compilation of|merged datasets|data compilation)\b",
    "survey": r"\b(?:questionnaire|respondents|(?:election|health|demographic|patient|travel|student|household|public opinion) survey|survey (?:of|data from) (?:households|students|consumers|patients|adults))\b",
}
BAD = re.compile(
    r"\b(?:2027|2028|memorandum|workshop|syllabus|symposium|call for papers|lecture|conference program|test record|like harry potter|linked collectors|EB-1A|percentile benchmark|exam questions|buy now|whatsapp|uci machine learning|uci repository|test upload|dummy dataset|weapon|explosive|missile|firearm|pathogen|gain.of.function|malware|exploit kit|ransomware|supplementary table \d+|untitled|dataset test)\b|@|https?://|<\||www\.",
    re.I,
)


def clean(t):
    return " ".join(html.unescape(re.sub("<[^>]+>", " ", t)).split())


def norm(t):
    return " ".join(re.findall("[a-z]+", unicodedata.normalize("NFKC", t).lower()))


def load_json(p):
    return list(map(json.loads, p.read_text().splitlines()))


def build(folder):
    old = load_json(DATA / "prior.jsonl")
    held = load_json(DATA / "uci.jsonl")
    excluded = {r["query"] for r in old if "query" in r and r["split"] == "validation"}
    dois = {
        s.lower() for r in old + held for s in [r.get("doi", ""), *r.get("related", [])]
    }
    titles = set()
    index = defaultdict(list)

    def remember(t, check):
        key = norm(t)
        words = set(key.split())
        if check:
            if key in titles or len(words) < 4:
                return False
            matches = Counter(
                i for word in words if len(word) >= 4 for i in index[word]
            )
            for w, hits in matches.items():
                if hits >= 2 and len(words & w) / len(words | w) >= 0.70:
                    return False
        titles.add(key)
        for word in words:
            if len(word) >= 4:
                index[word].append(frozenset(words))
        return True

    for r in old:
        if "doi" in r:
            remember(r["evidence"][0]["text"], False)
    for r in held:
        remember(r["title"], False)
    pool = []
    bydomain = defaultdict(list)
    for d, ts in TOPICS.items():
        for term in ts.split("|"):
            file = folder / (term + ".json")
            if term in excluded or not file.exists():
                continue
            for src in json.loads(file.read_text())["data"]:
                a = src["attributes"]
                if (
                    not a.get("titles")
                    or not 1950 <= int(a.get("publicationYear") or 0) <= 2026
                ):
                    continue
                title = clean(a["titles"][0]["title"])
                if (
                    not 22 <= len(title) <= 205
                    or BAD.search(title)
                    or not re.search(r"\b" + re.escape(term) + r"\b", title, re.I)
                    or not title.isascii()
                    and len(title.encode()) > 1.12 * len(title)
                ):
                    continue
                if a.get("language") and a["language"].lower()[:2] != "en":
                    continue
                if re.match(
                    r"^(figure|table|appendix|supplementary material|additional file|image|supplement|chart) [0-9s]|^10\.",
                    title,
                    re.I,
                ):
                    continue
                doi = src["id"].lower()
                related = sorted(
                    {
                        x["relatedIdentifier"].lower()
                        for x in a.get("relatedIdentifiers") or []
                        if x.get("relatedIdentifierType") == "DOI"
                        and x.get("relatedIdentifier")
                    }
                )
                if dois.intersection([doi, *related]) or doi.startswith("10.24432/"):
                    continue
                methods = [
                    k for k, pat in METHODS.items() if re.search(pat, title, re.I)
                ]
                if len(methods) > 1:
                    continue
                method = methods[0] if methods else "unknown"
                if d == "unknown" and method == "unknown":
                    continue
                if d == "unknown":
                    possible = [
                        k
                        for k, v in TOPICS.items()
                        if k != "unknown"
                        and any(
                            re.search(r"\b" + re.escape(q) + r"\b", title, re.I)
                            for q in v.split("|")
                        )
                    ]
                    domain = possible[0] if len(possible) == 1 else d
                else:
                    domain = d
                bydomain[domain].append(
                    dict(
                        project="doi-" + digest(doi)[:20],
                        revision=digest(a),
                        doi=doi,
                        related=related,
                        publisher=a["publisher"],
                        year=a["publicationYear"],
                        query=term,
                        location="titles[0]",
                        origin="datacite",
                        task="semantic",
                        answer=domain + "|" + method,
                        evidence=[dict(text=title)],
                        url="https://doi.org/" + doi,
                    )
                )
    counts = Counter()
    for d, group in bydomain.items():
        target = 220 if d in list(TOPICS)[:7] else 185 if d == "unknown" else 125
        group.sort(key=lambda r: (r["answer"].endswith("|unknown"), digest(r["doi"])))
        buckets = defaultdict(list)
        for r in group:
            buckets[r["query"]].append(r)
        ordered = sorted(
            [(j, key, r) for key, rs in buckets.items() for j, r in enumerate(rs)]
        )
        total = 0
        for j, key, r in ordered:
            if total >= target:
                break
            ids = [r["doi"], *r["related"]]
            if (
                dois.intersection(ids)
                or counts[d, r["publisher"]] >= 85
                or counts[d, key] >= 55
            ):
                continue
            if not remember(r["evidence"][0]["text"], True):
                continue
            dois.update(ids)
            counts[d, r["publisher"]] += 1
            counts[d, key] += 1
            total += 1
            r["id"] = "meta-" + digest(r["doi"])[:16]
            pool.append(r)
        print(d, total)
    print(len(pool), Counter(r["answer"].split("|")[1] for r in pool))
    (DATA / "sources/metadata.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in pool)
    )


if __name__ == "__main__":
    build(Path("raw9/metadata"))
