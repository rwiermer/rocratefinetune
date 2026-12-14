"""Offline evidence checks for attached computational crates produced by crateprep."""

import hashlib
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from .core import FIELDS, META, read_file, uri, valid_day, walk
from .export import validate


def refs(node, key):
    v = node.get(key, [])
    if not isinstance(v, list):
        v = [v]
    return [
        r.get("@id") if isinstance(r, dict) and isinstance(r.get("@id"), str) else None
        for r in v
    ]


def timed(a):
    try:
        start, end = [datetime.fromisoformat(a[k]) for k in ("startTime", "endTime")]
        return bool(start.tzinfo and end.tzinfo and start <= end)
    except (ValueError, TypeError, KeyError):
        return False


def inspect(folder, graph, errors=None, compare=None):
    nodes = {n["@id"]: n for n in graph}
    root = nodes["./"]
    files = {
        uri(p): p
        for p in walk(folder, (), [])
        if p != META and nodes.get(uri(p), {}).get("@type") == "File"
    }
    checks = []

    def add(key, title, status, evidence, fix):
        checks.append(
            dict(
                id=key,
                title=title,
                status=status,
                evidence=evidence[:12],
                evidence_count=len(evidence),
                guidance=fix,
            )
        )

    missing = [
        k
        for k in FIELDS
        if not str(root.get(k) or "").strip()
        or (k == "datePublished" and not valid_day(root.get(k)))
    ]
    add(
        "identity",
        "Required metadata",
        "gap" if missing else "met",
        ["Missing or invalid: " + k for k in missing] or [str(root[k]) for k in FIELDS],
        "Complete the title, description, publication date and license. Check that the license applies to all components.",
    )
    authors = refs(root, "author")
    names = [nodes[k]["name"] for k in authors if nodes.get(k, {}).get("name")]
    add(
        "credit",
        "Named creators",
        "met" if names and len(names) == len(authors) else "gap",
        names,
        "Include the dataset creator suggestion or add a creator in Metadata.",
    )
    add(
        "integrity",
        "Package and file integrity",
        "pending" if errors is None else "gap" if errors else "met",
        ["Draft inventory only"]
        if errors is None
        else errors
        or [f"{len(files)} attached files checked against size and SHA-256 records."],
        "Build and validate the crate. Investigate changed or missing files before using them.",
    )
    actions = [n for n in graph if n.get("@type") == "CreateAction"]
    from .workflow_checks import analyze

    workflow, conflicts, notes = analyze(folder, files, actions, refs)
    outputs = set()
    issues = []
    good = 0
    for a in actions:
        defects = list(conflicts.get(a["@id"], []))
        if a.get("actionStatus") != "http://schema.org/CompletedActionStatus":
            defects.append("completion")
        if not timed(a):
            defects.append("ordered, timezone-aware times")
        for key in ("instrument", "object", "result"):
            ids = refs(a, key)
            if not ids or any(i not in files for i in ids):
                defects.append("attached " + key)
        if defects:
            issues.append(str(a["@id"]) + ": check " + ", ".join(defects))
        else:
            good += 1
            outputs.update(refs(a, "result"))
    add(
        "trace",
        "Recorded input → code → output",
        "met" if actions and not issues else "gap",
        [
            f"{good} of {len(actions)} recorded actions have complete local links and times."
        ]
        + issues
        + notes
        + [
            a["@id"]
            + ": "
            + ", ".join(files.get(k, "?") for k in refs(a, "object"))
            + " → "
            + ", ".join(files.get(k, "?") for k in refs(a, "instrument"))
            + " → "
            + ", ".join(files.get(k, "?") for k in refs(a, "result"))
            for a in actions[:10]
        ],
        "Record the actual run in workflow-run.json and include the execution suggestion. Check any conflicts with static file access. Branches may be inactive at runtime.",
    )
    candidates = {
        k
        for k, v in files.items()
        if {s.lower() for s in Path(v).parts[:-1]}
        & {"results", "outputs", "output", "figures"}
    }
    uncovered = candidates - outputs
    add(
        "coverage",
        "Likely results linked to runs",
        "review" if not candidates or uncovered else "met",
        [
            f"{len(candidates & outputs)} of {len(candidates)} files in common result folders are linked."
        ]
        + ["Unlinked: " + files[k] for k in sorted(uncovered)],
        "Review the inferred output list against the study’s main claims. Other folders may also contain results.",
    )
    add(
        "command",
        "Run instructions",
        *workflow["command"],
        "Check the working directory and include an invocation of each workflow script.",
    )
    add(
        "environment",
        "Runtime and dependency versions",
        *workflow["environment"],
        "Declare imported packages and exact versions. Check aliases, optional modules and external tools manually.",
    )
    add(
        "parameters",
        "Parameters and randomness",
        *workflow["parameters"],
        "Check seeds, parameters and hardware sensitivity. Document deterministic steps.",
    )
    add(
        "verification",
        "Expected results and acceptance criteria",
        *workflow["verification"],
        "Link each result to a numerical expectation, tolerance or assertion. Review its scientific meaning.",
    )
    compare_rows = []
    status = "not_requested"
    if compare is not None:
        if errors is None or errors or issues or not outputs:
            status = "blocked"
        else:
            compare = compare.resolve(strict=True)
            folder = folder.resolve()
            if (
                not compare.is_dir()
                or compare.is_relative_to(folder)
                or folder.is_relative_to(compare)
            ):
                raise ValueError("Provide a separate rerun directory outside the crate")
            rerun = set(walk(compare, (), []))
            for k in sorted(outputs):
                path = files[k]
                expected = nodes[k]["sha256"]
                actual = None
                if path in rerun:
                    if (compare / path).samefile(folder / path):
                        raise ValueError("Rerun output is the original file")
                    actual = read_file(compare / path)[1]
                compare_rows.append(
                    dict(
                        path=path,
                        expected=expected,
                        observed=actual,
                        status="missing"
                        if actual is None
                        else "match"
                        if actual == expected
                        else "different",
                    )
                )
            status = (
                "match"
                if all(r["status"] == "match" for r in compare_rows)
                else "mismatch"
            )
    return dict(
        profile="crateprep-computational/2",
        stage="draft" if errors is None else "crate",
        metrics=dict(
            recorded_actions=len(actions),
            complete_actions=good,
            linked_outputs=len(outputs),
            candidate_outputs=len(candidates),
            linked_candidates=len(candidates & outputs),
            candidate_coverage=len(candidates & outputs) / len(candidates)
            if candidates
            else None,
        ),
        counts=dict(Counter(c["status"] for c in checks)),
        checks=checks,
        comparison=dict(status=status, outputs=compare_rows),
        independent_reproduction="unverified",
        scope="The assessment engine reads files without executing project code. Matching bytes cannot establish an independent rerun or scientific validity.",
    )


def assess(folder, compare=None):
    folder = folder.resolve(strict=True)
    if (folder / META).is_symlink():
        raise ValueError("Symlinked metadata")
    try:
        graph = json.loads((folder / META).read_text(encoding="utf8"))["@graph"]
        if not isinstance(graph, list) or not any(n.get("@id") == "./" for n in graph):
            raise ValueError("Missing crate root")
        result = inspect(folder, graph, validate(folder), compare)
        result["descriptor_sha256"] = hashlib.sha256(
            (folder / META).read_bytes()
        ).hexdigest()
        return result
    except (KeyError, AttributeError, TypeError, IndexError) as e:
        raise ValueError("Unsupported or malformed crateprep graph") from e
