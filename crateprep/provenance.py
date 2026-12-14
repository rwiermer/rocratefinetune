"""Workflow plans and recorded actions are separate evidence classes."""

import csv
import io
import json
import re
from datetime import datetime


def plans(path, text, inventory):
    if path.lower().endswith("makefile"):
        for i, s in enumerate(text.splitlines(), 1):
            m = re.fullmatch(r"([\w./-]+):\s*([^#;]*)", s)
            if not m or m[1].startswith(".") or "$" in m[2]:
                continue
            yield (
                f"L{i}",
                dict(
                    name=m[1],
                    inputs=[x for x in m[2].split() if x in inventory],
                    outputs=[m[1]] if m[1] in inventory else [],
                ),
            )
    else:
        rx = r"^\s*(?:rule|process|workflow|task)\s+([A-Za-z0-9_]+)\s*[:{]"
        for i, s in enumerate(text.splitlines(), 1):
            if m := re.match(rx, s):
                yield f"L{i}", dict(name=m[1], inputs=[], outputs=[])


def executions(path, text, inventory):
    if path.lower().endswith((".txt", ".tsv")):
        for n, r in enumerate(csv.DictReader(io.StringIO(text), delimiter="\t"), 2):
            if not all(r.get(k) for k in ("task_id", "hash", "name", "status", "exit")):
                continue
            if r["status"] != "COMPLETED" or r["exit"] != "0":
                continue
            yield (
                f"L{n}",
                dict(name=r["name"][:200], identifier=r["hash"], inputs=[], outputs=[]),
            )
        return
    obj = json.loads(text)
    if not isinstance(obj, dict) or obj.get("schema") != "crateprep-run/1":
        raise ValueError("Expected crateprep-run/1")
    for n, r in enumerate(obj["runs"]):
        if (
            r.get("status") != "completed"
            or type(r.get("exitCode")) is not int
            or r["exitCode"] != 0
        ):
            continue
        start, end = [datetime.fromisoformat(r[k]) for k in ("startTime", "endTime")]
        if start.tzinfo is None or end.tzinfo is None or start > end:
            raise ValueError("Invalid times")
        if not isinstance(r["name"], str) or not r["name"].strip():
            raise ValueError("Missing name")
        if (
            any(not isinstance(r[k], list) for k in ("inputs", "outputs"))
            or not r["outputs"]
        ):
            raise ValueError("Missing file lists")
        if any(
            x not in inventory for x in [r["instrument"], *r["inputs"], *r["outputs"]]
        ):
            raise ValueError("Unresolved run file")
        yield (
            f"/runs/{n}",
            {
                k: r[k]
                for k in (
                    "name",
                    "startTime",
                    "endTime",
                    "inputs",
                    "outputs",
                    "instrument",
                )
            },
        )
