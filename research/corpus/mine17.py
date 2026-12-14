"""Rebuild weak supervision from archived DataCite API search responses."""

import argparse
import collections
import hashlib
import html
import json
import random
import re
from pathlib import Path

from research.paths import DATA


def sha(x):
    return hashlib.sha256(x.encode()).hexdigest()


def norm(t):
    return " ".join(re.findall("[a-z]+", t.lower()))


def clean(t):
    return " ".join(html.unescape(re.sub("<[^>]+>", " ", t)).split())


RULES = {
    "hypothesis": r"\b(?:we (?:hypothesi[sz]e[d]?|predicted|expect(?:ed)?|postulate[d]?|speculate[d]?|predict that)|our (?:main |first |second )?(?:hypothesis|prediction)|(?:test|tested|testing) the (?:null )?hypothesis|we (?:sought|aimed) to test whether|we asked whether|our (?:original )?hypotheses|we (?:propose|proposed) that)\b",
    "finding": r"\b(?:we (?:found|find|observed|show|showed|demonstrate|conclude|detected|identified|revealed)|(?:results|findings|analysis|analyses|simulations) (?:show|reveal|suggest|confirm|demonstrate|indicate)(?:s|ed|d)?|was significantly|were significantly|significantly (?:higher|lower|increased|reduced)|was (?:strongly|positively|negatively) (?:associated|correlated)|outperformed|our results|we report that|there (?:was|were) no significant)\b",
    "method": r"\b(?:we (?:used|measured|collected|sampled|conducted|performed|assessed|analy[sz]ed|calculated|estimated|applied|computed|fitted|evaluated|compared|simulated)|(?:data|samples|measurements) were (?:collected|measured|analy[sz]ed|obtained|recorded|taken)|was (?:measured|calculated|determined|assessed) (?:using|by|with))\b",
    "background": r"\b(?:is (?:an? |the )?(?:important|critical|major|common|fundamental|essential|key|widely|one of|growing)|plays? (?:a|an) (?:key|important|critical|major|crucial)|remains? (?:poorly|unclear|unknown|a challenge)|previous (?:studies|research)|little is known|has (?:long )?been (?:widely|extensively)|are (?:among the|widely|known to)|in recent (?:years|decades)|this (?:dataset|repository|data set) (?:contains|includes|provides))\b",
}


def create(src, out):
    topics = {
        t: k
        for k, terms in json.loads((DATA / "topics.json").read_text()).items()
        for t in terms.split("|")
        if k != "unknown"
    }
    parents = {}

    def leader(k):
        parents.setdefault(k, k)
        while parents[k] != k:
            parents[k] = parents[parents[k]]
            k = parents[k]
        return k

    def merge(a, b):
        x, y = sorted([leader(a), leader(b)])
        parents[y] = x

    rows = []
    for p in sorted(src.glob("*.json")):
        if p.stem not in topics:
            continue
        for r in json.loads(p.read_bytes()).get("data", []):
            a = r["attributes"]
            doi = r["id"].lower()
            for item in a.get("relatedIdentifiers") or []:
                if item.get("relatedIdentifierType") == "DOI" and item.get(
                    "relationType"
                ) not in ("References", "Cites", "IsCitedBy", "IsReferencedBy"):
                    merge(doi, item["relatedIdentifier"].lower())
            title = norm((a.get("titles") or [{}])[0].get("title", ""))
            if len(title) > 24:
                merge(doi, "title:" + sha(title))
            for j, obj in enumerate(a.get("descriptions") or []):
                if obj.get("descriptionType") not in ("Abstract", "Methods"):
                    continue
                for text in re.split(
                    r"(?<=[.!?])\s+(?=[A-Z])",
                    clean(obj.get("description") or "")[:12000],
                ):
                    if (
                        not 54 <= len(text) <= 320
                        or not 10 <= len(text.split()) <= 46
                        or re.search(
                            r"@|https?://|<\||www\.|[\u4e00-\u9fff]|(?i:\b(?:malware|weapon|pathogen|antibody|plasmid|transfection|exploit|virulence|virus|vaccine|pcr|sars|explosive|firearm|infection)\b)",
                            text,
                        )
                    ):
                        continue
                    kinds = [
                        k for k, pat in RULES.items() if re.search(pat, text, re.I)
                    ]
                    if len(kinds) != 1:
                        continue
                    rows.append(
                        dict(
                            text=text,
                            role=kinds[0],
                            doi=doi,
                            domain=topics[p.stem],
                            query=p.stem,
                            location=f"descriptions[{j}]",
                            sha256=sha(text),
                        )
                    )
    rng = random.Random(1717)
    rng.shuffle(rows)
    rows.sort(key=lambda r: r["role"] != "hypothesis")
    used = set()
    seen = set()
    count = collections.Counter()
    chosen = []
    for r in rows:
        key = leader(r["doi"])
        words = norm(r["text"]).split()
        grams = {tuple(words[i : i + 9]) for i in range(len(words) - 8)}
        if (
            not grams
            or key in used
            or grams & seen
            or count[r["role"], r["domain"]] >= 55
        ):
            continue
        used.add(key)
        seen.update(grams)
        count[r["role"], r["domain"]] += 1
        chosen.append(dict(**r, family=sha(key)))
    rng.shuffle(chosen)
    for role in RULES:
        pool = [r for r in chosen if r["role"] == role]
        for i, r in enumerate(pool):
            r["split"] = (
                "blind"
                if i < min(25, len(pool) // 10)
                else "test"
                if i % 10 == 0
                else "dev"
                if i % 10 == 1
                else "train"
            )
    print(
        len(chosen),
        collections.Counter((r["split"], r["role"]) for r in chosen),
        collections.Counter(r["domain"] for r in chosen),
    )
    for r in chosen:
        if r["split"] == "blind":
            del r["role"]
    out.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in chosen),
        encoding="utf8",
    )


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("src", type=Path)
    a.add_argument("out", type=Path)
    p = a.parse_args()
    create(p.src, p.out)
