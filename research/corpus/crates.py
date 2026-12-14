"""Rebuild, validate and score complete selected payloads in disposable directories."""

import json
import sys
import tempfile
from pathlib import Path

from cratebench.learn import digest
from cratebench.public import acquire, fingerprint, normalized, unpack
from crateprep.core import FIELDS, META, database, review, scan, uri
from crateprep.export import build, validate
from crateprep.semantic import save, select, semantic_prompt
from research.evaluation.score import read
from research.paths import MODELS, RESULTS

W = RESULTS / "whole"


class Replay:
    policy = read(MODELS / "balanced/policy.json")
    digest = policy["model"]

    def __init__(self, key):
        self.by = {r["field"]: r for r in read(W / "balanced.json") if r["id"] == key}

    def predict_tags(self, packet):
        from cratebench.selective import decide

        result = []
        for field in ("domain", "method"):
            r = self.by[field]
            if digest(semantic_prompt(packet)) != r["prompt_hash"]:
                raise ValueError("Stale predictions")
            result.append(decide(field, r["model"], r["confidence"], self.policy))
        return result


def run(r, archive, tmp, replay=False, registry=None, independent=False):
    source, state, dest = tmp / "repo", tmp / "state", tmp / "out"
    if (
        unpack(archive, source, r["commit"], allow_branch=r["group"] == "research")
        != r["tree_sha256"]
    ):
        raise ValueError(r["repo"])
    baseline = scan(source, state)
    pre = (
        scan(source, state, package_root=True) if r["group"] == "holdout" else baseline
    )
    fields = pre["fields"]
    with database(state) as db:
        model = Replay(r["id"]) if replay else None
        enriched = save(db, model, research=True, cache=registry)
        packet = enriched["packet"]
        chosen = []
        edges = []
        seen = set()
        from crateprep.context import MULTI

        for p in enriched["proposals"]:
            k = p["subject"], p["field"]
            if p["origin"] == "static-access":
                edges.append(
                    {
                        "source": p["subject"],
                        "target": p["value"],
                        "directions": p["directions"],
                        "lines": [x["location"] for x in p["evidence"]],
                    }
                )
            if k not in seen or p["field"] in MULTI | {"mentions"}:
                chosen.append(str(p["id"]))
            seen.add(k)
        select(db, ",".join(chosen) or "none")
        synthetic = {
            k: "2000-01-01" if k == "datePublished" else "TEST ONLY"
            for k in FIELDS
            if k not in fields
        }
        review(db, [k + "=" + v for k, v in synthetic.items()], True)
        build(db, dest)
        errors = validate(dest)
        graph = {x["@id"]: x for x in read(dest / META)["@graph"]}
        if errors:
            raise ValueError(errors)
        root = graph["./"]
        if replay:
            expected = [
                model.by[f]["deployed"]
                for f in ("domain", "method")
                if model.by[f]["deployed"] != "unknown"
            ]
            if root.get("keywords", []) != expected:
                raise ValueError((expected, root))
        for k, v in fields.items():
            if root[k] != v:
                raise ValueError(k)
        for e in edges:
            if {"@id": uri(e["target"])} not in graph[uri(e["source"])].get(
                "mentions", []
            ):
                raise ValueError(e)
        if sum(x["@type"] == "File" for x in graph.values()) != pre["files"]:
            raise ValueError("File count mismatch")
        from crateprep import independent as validator

        ext = validator.check(dest) if independent else None
        facts = {}
        if "names" in r:
            facts["name"] = (
                None
                if not fields.get("name")
                else normalized(fields["name"]) in list(map(normalized, r["names"]))
            )
        if "descriptions" in r:
            facts["description"] = (
                None
                if not fields.get("description")
                else fingerprint(fields["description"]) in r["descriptions"]
            )
        return {
            "id": r["id"],
            "external": ext,
            "warnings": enriched["metadata_warnings"],
            "registry": enriched["doi_records"],
            "extensions": [
                p
                for p in enriched["proposals"]
                if p["field"] in MULTI | {"resourceLicense"}
            ],
            "nodes": len(graph) - 2 - pre["files"],
            "group": r["group"],
            "files": pre["files"],
            "bytes": pre["bytes"],
            "skipped": len(pre["skipped_or_warned"]),
            "keywords": root.get("keywords", []),
            "valid": True,
            "payload": pre["digest"],
            "crate": digest(read(dest / META)),
            "baseline": list(baseline["fields"]),
            "baseline_name": None
            if "names" not in r or "name" not in baseline["fields"]
            else normalized(baseline["fields"]["name"])
            in list(map(normalized, r["names"])),
            "prefill": list(fields),
            "facts": facts,
            "static": edges,
            "pathways": enriched["pathways"],
            "discovery": enriched["discovery"],
            "skipped_retrieval": len(enriched["skipped_retrieval"]),
            "packet": packet,
            "prompt_hash": digest(semantic_prompt(packet)),
            "rules": enriched["rules"],
        }


def collect(cache, out, offline, replay=False):
    out.mkdir(exist_ok=True, parents=True)
    if any(out.iterdir()):
        raise ValueError("Choose a fresh output directory for this run")
    for r in read(W / "projects.json"):
        path = out / (r["id"] + ".json")
        with tempfile.TemporaryDirectory() as tmp:
            row = run(r, acquire(r, cache, offline), Path(tmp), replay)
            path.write_text(json.dumps(row))
            print(r["id"], row["files"], len(row["static"]), flush=True)


if __name__ == "__main__":
    collect(
        Path(sys.argv[1]),
        Path(sys.argv[2]),
        "--offline" in sys.argv,
        "--replay" in sys.argv,
    )
