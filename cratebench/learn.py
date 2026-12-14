"""Generate supervised examples, audit project splits and run local experiments."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

from crateprep.core import database, scan
from crateprep.relations import packet, parse, relation_prompt
from crateprep.semantic import DOMAINS, METHODS, collect, semantic_prompt

from .holdout import verified
from .public import fingerprint, suite

WORDS = {"R": "read", "W": "write", "B": "both", "N": "none"}
VALIDATION = {"SeattleBike", "finance-vix", "nycflights13"}


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def save(path, data):
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )


def allowed(task, label):
    if task == "flow":
        return label in WORDS.values()
    parts = label.split("|")
    return (
        task == "semantic"
        and len(parts) == 2
        and parts[0] in (*DOMAINS, "unknown")
        and parts[1] in (*METHODS, "unknown")
    )


def example(project, revision, task, evidence, label, origin, location):
    if not allowed(task, label):
        raise ValueError("Invalid label")
    if task == "flow":
        if not evidence["snippets"]:
            raise ValueError("Empty snippets")
        prompt = relation_prompt(evidence["target"], evidence["snippets"])
    else:
        if not evidence:
            raise ValueError("Empty documentation")
        prompt = semantic_prompt(evidence)
    return {
        "project": project,
        "revision": revision,
        "task": task,
        "prompt": prompt,
        "answer": label,
        "origin": origin,
        "location": location,
        "evidence_sha256": digest(evidence),
        "split": "validation" if project in VALIDATION else "train",
    }


def generated(cache, offline):
    tags = suite("semantics")
    edges = suite("relations")
    for c in suite():
        key = c["id"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            verified(c, cache, root, offline)
            state = Path(tmp) / "state"
            scan(root, state)
            with database(state) as db:
                doc, _ = collect(db)
            yield example(
                key,
                c["commit"],
                "semantic",
                doc,
                "|".join(tags[key][:2]),
                "development",
                tags[key][2],
            )
            src, targets = edges[key]
            parsed = parse(src, (root / src).read_bytes())
            for target, (label, where) in targets.items():
                _, lines = packet(src, target, parsed)
                if lines:
                    yield example(
                        key,
                        c["commit"],
                        "flow",
                        {"target": target, "snippets": lines},
                        WORDS[label],
                        "development",
                        src + ":" + where,
                    )


def correction(row):
    if row.get("approved") is not True or row.get("training_permitted") is not True:
        raise ValueError("Review and permission required")
    if not all(
        isinstance(row[k], str) and row[k].strip()
        for k in ("project", "revision", "location", "reviewer")
    ):
        raise ValueError("Missing provenance")
    item = example(
        row["project"],
        row["revision"],
        row["task"],
        row["evidence"],
        row["answer"],
        "review:" + row["reviewer"],
        row["location"],
    )
    if row["project"] not in {c["id"] for c in suite()}:
        item["split"] = row.get("split", "train")
    return item


def audit(rows):
    blocked = {
        v.lower()
        for c in suite("holdout")
        for v in (c["id"], c["repo"], c["commit"], c["tree_sha256"], c["doc_sha256"])
    }
    seen = set(suite("reserved").values())
    splits = {}
    for r in rows:
        name = r["project"].lower().rstrip("/").split("/")[-1].removesuffix(".git")
        parts = r["project"].casefold().split("/")
        if (
            "cran" in parts
            and parts.index("cran") + 1 < len(parts)
            and parts[parts.index("cran") + 1].removesuffix(".git") in blocked
        ):
            raise ValueError("Reserved project")
        if not name or blocked.intersection(
            [name, r["revision"].lower(), r["evidence_sha256"]]
        ):
            raise ValueError("Reserved project")
        if not allowed(r["task"], r["answer"]):
            raise ValueError("Invalid answer")
        split = r["split"]
        if split not in ("train", "validation"):
            raise ValueError("Unknown split")
        for k in (name, r["revision"].lower(), r["evidence_sha256"]):
            if splits.setdefault(k, split) != split:
                raise ValueError("Split leakage")
        key = fingerprint(r["prompt"])
        if key in seen:
            raise ValueError("Reserved or duplicate prompt")
        seen.add(key)
    if set(splits.values()) != {"train", "validation"}:
        raise ValueError("Need train and validation projects")


def prepare(out, cache=None, offline=True, feedback=None, permit=False):
    if cache and not permit:
        raise ValueError("Confirm permission to train on selected development sources")
    rows = list(generated(cache, offline)) if cache else []
    if feedback:
        for line in feedback.read_text().splitlines():
            item = correction(json.loads(line))
            matches = [r for r in rows if r["prompt"] == item["prompt"]]
            if matches:
                old = matches[0]
                if old["origin"] != "development" or any(
                    old[k] != item[k]
                    for k in ("project", "revision", "evidence_sha256")
                ):
                    raise ValueError("Conflicting correction")
                rows.remove(old)
            rows.append(item)
    audit(rows)
    out.mkdir(parents=True, exist_ok=False)
    counts = {}
    for split in ("train", "validation"):
        group = [r for r in rows if r["split"] == split]
        counts[split] = {
            k: sum(r["task"] == k for r in group) for k in ("flow", "semantic")
        }
        (out / (split + ".jsonl")).write_text(
            "".join(json.dumps(r) + "\n" for r in group)
        )
    meta = {
        "counts": counts,
        "sha256": digest(sorted(rows, key=lambda x: x["prompt"])),
        "holdout_sha256": digest(suite("holdout")),
    }
    save(out / "dataset.json", meta)
    return meta


def load(folder):
    rows = []
    for split in ("train", "validation"):
        for line in (folder / (split + ".jsonl")).read_text().splitlines():
            row = json.loads(line)
            if row["split"] != split:
                raise ValueError("Wrong file")
            rows.append(row)
    audit(rows)
    meta = json.loads((folder / "dataset.json").read_text())
    if digest(sorted(rows, key=lambda x: x["prompt"])) != meta["sha256"] or meta[
        "holdout_sha256"
    ] != digest(suite("holdout")):
        raise ValueError("Dataset changed")
    return rows


def export_review(state, project, out, source=None, target=None):
    """Emit an unapproved, editable training record without changing state."""
    from crateprep.core import current, summary
    from crateprep.relations import LIMIT

    with database(state) as db:
        snap = current(db)
        revision = summary(db)["digest"]
        if source:
            path = Path(snap["source"]) / source
            keys = {
                r["path"]: r
                for r in db.execute(
                    "SELECT * FROM files WHERE snapshot=?", (snap["id"],)
                )
            }
            if (
                source not in keys
                or target not in keys
                or source == target
                or path.resolve() != path
                or keys[source]["size"] > LIMIT
            ):
                raise ValueError("Unsafe source or target")
            with path.open("rb") as f:
                data = f.read(LIMIT + 1)
            if hashlib.sha256(data).hexdigest() != keys[source]["sha256"]:
                raise ValueError("Rescan changed source")
            _, lines = packet(source, target, parse(source, data))
            if not lines:
                raise ValueError("No matching evidence")
            task = "flow"
            evidence = {"target": target, "snippets": lines}
            location = source
        else:
            if target:
                raise ValueError("Missing source")
            task = "semantic"
            evidence, _ = collect(db)
            if not evidence:
                raise ValueError("No documentation")
            location = ",".join(x["path"] + ":" + x["location"] for x in evidence)
    row = {
        "project": project,
        "revision": revision,
        "task": task,
        "evidence": evidence,
        "location": location,
        "approved": False,
        "training_permitted": False,
        "reviewer": "",
        "answer": "",
        "split": "train",
    }
    with out.open("x") as f:
        f.write(json.dumps(row) + "\n")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("review")
    p.add_argument("--state", type=Path, required=True)
    p.add_argument("--project", required=True)
    p.add_argument("--source")
    p.add_argument("--target")
    p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--cache", type=Path)
    p.add_argument("--offline", action="store_true")
    p.add_argument("--permit-development", action="store_true")
    p.add_argument("--feedback", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("audit")
    p.add_argument("dataset", type=Path)
    p = sub.add_parser("train")
    p.add_argument("dataset", type=Path)
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--cpu", action="store_true")
    p.add_argument("--epochs", type=int, default=3)
    p.add_argument("--sizes", type=int, nargs="+")
    p.add_argument("--seed", type=int, default=42)
    p = sub.add_parser("compare")
    p.add_argument("baseline", type=Path)
    p.add_argument("candidate", type=Path)
    p = sub.add_parser("evaluate")
    p.add_argument("--base", required=True, type=Path)
    p.add_argument("--adapter", type=Path)
    p.add_argument("--cache", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--cpu", action="store_true")
    a = parser.parse_args()
    if a.cmd == "review":
        export_review(a.state, a.project, a.out, a.source, a.target)
    elif a.cmd == "prepare":
        print(prepare(a.out, a.cache, a.offline, a.feedback, a.permit_development))
    elif a.cmd == "audit":
        print(len(load(a.dataset)), "audited examples")
    else:
        from . import training

        if a.cmd == "train":
            training.sweep(a)
        elif a.cmd == "evaluate":
            training.evaluate(a)
        else:
            raise SystemExit(training.compare(a.baseline, a.candidate))


if __name__ == "__main__":
    main()
