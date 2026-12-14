"""Compute label-specific citations on the frozen inputs without using predictions."""

import json

from cratebench.learn import digest, save
from cratebench.public import suite
from cratebench.selective import FIELDS
from crateprep.ground import code_support, support
from crateprep.relations import classify, parse
from research.evaluation.measure import test, validation
from research.paths import DATA


def build():
    dest = {}
    refs = {r["id"]: r for r in suite("holdout")}
    catalog = {
        r["id"]: r
        for r in map(json.loads, (DATA / "prior.jsonl").read_text().splitlines())
    }
    urls = {
        r["id"]: r["url"]
        for r in map(json.loads, (DATA / "uci.jsonl").read_text().splitlines())
    }
    code = {r[0]: r[1] for r in suite("challenge")}
    stress = {r[0]: r[1] for r in json.loads((DATA / "probes.json").read_text())}
    cases = {r[0]: r[2] for r in suite("challenge")}
    for label, src, target, neg, pos in json.loads((DATA / "probes.json").read_text()):
        cases[label + "-none"] = neg
        for direction in ("read", "write", "both"):
            cases[label + "-" + direction] = pos
    for name, key, task, p, *_ in [*validation(), *test()]:
        text = p.rsplit("<|im_start|>user\n", 1)[1].split("<|im_end|>")[0]
        if task == "flow":
            inp = json.loads(text)
            if name == "validation":
                src = catalog[key]["location"]
                if catalog[key]["language"] == "R" and not src.lower().endswith(".r"):
                    src = "excerpt.R"
            elif name == "stress":
                src = stress[key.rsplit("-", 1)[0]]
            else:
                src = code[key]
            if name == "validation":
                content = "\n".join(x[1] for x in inp["source"])
                filename = (
                    "example.R" if catalog[key]["language"] == "R" else "example.py"
                )
            else:
                content, filename = cases[key], src
            hints = classify(
                filename, inp["target"], parse(filename, content.encode())
            )["rule_evidence"]
            rule = {}
            for direction, locs in hints.items():
                actual = (
                    locs
                    if name != "validation"
                    else [inp["source"][int(n[1:].split(">")[-1]) - 1][0] for n in locs]
                )
                rule[direction[:-1]] = ", ".join(actual)
            if "read" in rule and "write" in rule:
                rule["both"] = rule["read"] + " + " + rule["write"]
            proof = code_support(src, inp["target"], inp["source"])
            evidence = {
                k: proof[d][0]["location"]
                for k, d in [("read", "R"), ("write", "W")]
                if d in proof
            }
            if "read" in evidence and "write" in evidence:
                evidence["both"] = evidence["read"] + " + " + evidence["write"]
        else:
            src = (
                refs[key]["doc"]
                if name == "holdout"
                else urls[key]
                if name == "uci"
                else catalog[key]["url"]
            )
            evidence = {}
            rule = {}
            for field in ("domain", "method"):
                for label in FIELDS[field]:
                    for z in support(
                        field,
                        label,
                        [dict(text=line) for line in text.splitlines()],
                        "rules",
                    ):
                        rule[label] = (
                            f"char {text.index(z['text']) + z['start'] + 1} · {z['match']}"
                        )
                        break
                    matches = support(
                        field, label, [dict(text=line) for line in text.splitlines()]
                    )
                    if matches:
                        m = matches[0]
                        evidence[label] = (
                            f"char {text.index(m['text']) + m['start'] + 1} · {m['match']}"
                        )
        dest[digest(p)] = dict(source=src, matches=evidence, rules=rule)
    assert len(dest) == 408
    save(DATA / "grounding.json", dest)


if __name__ == "__main__":
    build()
