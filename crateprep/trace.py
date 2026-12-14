"""Follow attached claim outputs back through declared or statically inferred producers."""

from collections import defaultdict, Counter
from datetime import datetime
from pathlib import PurePosixPath as P
from . import relations
from .workflow_checks import resolve
from .readiness import refs, timed
from .claim_values import compare


def scripts(folder, paths, preferred, warnings):
    found = {}
    candidates = sorted(
        (
            p
            for p in paths
            if P(p).suffix.lower() in {".py", ".r", ".rmd", ".qmd", ".ipynb"}
        ),
        key=lambda p: (p not in preferred, p),
    )
    if len(candidates) > 128:
        warnings.append("Static analysis limited to 128 scripts.")
    for script in candidates[:128]:
        try:
            with (folder / script).open("rb") as f:
                raw = f.read(262145)
            if len(raw) > 262144:
                raise ValueError()
            calls = relations.parse(script, raw)[0]
        except (
            ValueError,
            TypeError,
            AttributeError,
            RecursionError,
            OSError,
            SyntaxError,
            KeyError,
            IndexError,
        ):
            warnings.append("Could not inspect " + script)
            continue
        access = {"R": {}, "W": {}, "issues": []}
        if len(calls) > 256:
            access["issues"].append("File access list truncated.")
        for token, mode, line in calls[:256]:
            matches = resolve(token, str(P(script).parent), paths)
            if len(matches) != 1:
                access["issues"].append(
                    ("Missing" if not matches else "Ambiguous")
                    + " file at "
                    + line
                    + " · "
                    + token[:160]
                )
            for path in matches:
                for side in "RW" if mode == "B" else mode:
                    if side in ("R", "W"):
                        access[side][path] = line
        found[script] = access
    return found


def producers(folder, files, graph, warnings):
    paths = set(files.values())
    actions = [a for a in graph if a.get("@type") == "CreateAction"]
    preferred = {files[k] for a in actions for k in refs(a, "instrument") if k in files}
    code = scripts(folder, paths, preferred, warnings)
    index = defaultdict(list)
    for a in actions:
        issues = []
        if a.get("actionStatus") not in (
            "http://schema.org/CompletedActionStatus",
            "https://schema.org/CompletedActionStatus",
        ) or not timed(a):
            issues.append("Completion or ordered timestamps missing.")

        def linked(key):
            ids = refs(a, key)
            if not ids:
                issues.append("No " + key + " link.")
            for k in ids:
                if k not in files:
                    issues.append("Missing " + key + " · " + str(k)[:160])
            return sorted({files[k] for k in ids if k in files})

        instruments = linked("instrument")
        ins = linked("object")
        outs = linked("result")
        script = instruments[0] if len(instruments) == 1 else None
        if not script:
            issues.append("Expected one attached instrument.")
        io = code.get(script, {})
        if io:
            issues.extend(io["issues"])
            for mode, declared in [("R", ins), ("W", outs)]:
                if io[mode] and not set(declared) & io[mode].keys():
                    issues.append(
                        "Static "
                        + ("reads" if mode == "R" else "writes")
                        + " disagree with the run record."
                    )
                for other in sorted(io[mode].keys() - set(declared)):
                    issues.append(
                        "Undeclared "
                        + ("read" if mode == "R" else "write")
                        + " · "
                        + other
                    )
        for output in outs:
            index[output].append(
                dict(
                    kind="record",
                    action=a.get("@id"),
                    start=a.get("startTime"),
                    end=a.get("endTime"),
                    inputs=ins,
                    script=script,
                    output=output,
                    issues=issues.copy(),
                    reads={k: v for k, v in io.get("R", {}).items() if k in ins},
                    write=io.get("W", {}).get(output),
                )
            )
    for script, io in code.items():
        for output, line in io["W"].items():
            if any(x["script"] == script for x in index[output]):
                continue
            issues = io["issues"].copy()
            if not io["R"]:
                issues.append("No input identified.")
            index[output].append(
                dict(
                    kind="static",
                    inputs=sorted(io["R"]),
                    script=script,
                    output=output,
                    reads=io["R"],
                    write=line,
                    issues=issues,
                )
            )
    return index


def chain(output, index):
    steps = []
    issues = []
    leaves = set()
    done = set()

    def visit(target, stack, before=None):
        if target in stack:
            issues.append("Cycle at " + target)
            return
        options = index.get(target, [])
        if not options:
            if not stack or any(
                x.lower() in ("results", "output", "outputs", "intermediate", "derived")
                for x in P(target).parts[:-1]
            ):
                issues.append("Missing producer for " + target)
            leaves.add(target)
            return
        if len(options) != 1:
            issues.append(
                "Ambiguous producers for "
                + target
                + " · "
                + ", ".join(str(x.get("action") or x["script"]) for x in options[:8])
            )
            return
        step = options[0]
        if (
            before
            and step.get("end")
            and not step["issues"]
            and datetime.fromisoformat(step["end"]) > before
        ):
            issues.append("Upstream completion follows downstream start for " + target)
        if target in done:
            return
        if len(stack) >= 12 or len(done) >= 32 or len(step["inputs"]) > 64:
            issues.append("Trace limit reached at " + target)
            return
        done.add(target)
        issues.extend(step["issues"])
        when = (
            datetime.fromisoformat(step["start"])
            if not step["issues"] and step.get("start")
            else None
        )
        for source in step["inputs"]:
            visit(source, stack | {target}, when)
        steps.append(step)

    visit(output, set())
    status = (
        "incomplete"
        if issues
        else "inferred"
        if any(s["kind"] == "static" for s in steps)
        else "recorded"
    )
    return dict(
        status=status,
        steps=steps,
        issues=list(dict.fromkeys(issues))[:24],
        inputs=sorted(leaves),
    )


def enrich(science, folder, files, graph, report, rerun=None):
    warnings = []
    claims = []
    counts = Counter()
    paths = set(files.values())
    index = producers(folder, files, graph, warnings) if science["claims"] else {}
    reruns = {r["path"]: r for r in report["comparison"]["outputs"]}
    integrity = next(
        (x["status"] for x in report["checks"] if x["id"] == "integrity"), "review"
    )
    if integrity == "gap":
        warnings.append(
            "File integrity failed. Values describe the current files only."
        )
    budget = 100
    for c in science["claims"]:
        review = science.get("review", {}).get(c["id"], {})
        chosen = review.get("output")
        targets = sorted(
            {
                x["path"]
                for x in c["links"]
                if x["status"] == "attached" and x["path"] in paths
            }
        )
        reason = None
        if chosen in paths:
            targets = [chosen]
        if not targets:
            reason = (
                "No attached output. Resolve the citation or select a supporting file."
            )
        elif len(targets) > 1:
            reason = "Several attached files. Select one supporting file."
        elif not budget:
            reason = "Output inspection limit reached."
        if reason:
            trace = dict(
                status="unresolved",
                issues=[reason],
                steps=[],
                inputs=[],
                values=dict(status="unchecked", cells=[]),
            )
        else:
            budget -= 1
            target = targets[0]
            trace = chain(target, index)
            trace.update(output=target, selection="reviewer" if chosen else "citation")
            source = None
            if trace["status"] != "incomplete" and trace["steps"]:
                direct = trace["steps"][-1]["inputs"]
                if len(direct) == 1 and P(direct[0]).suffix.lower() in (".csv", ".tsv"):
                    source = direct[0]
            trace["values"] = compare(folder, target, c, source)
            if target in reruns:
                row = reruns[target]
                trace["rerun"] = dict(bytes=row["status"])
                if rerun and row["status"] in {"match", "different"}:
                    trace["rerun"]["values"] = compare(rerun, target, c)
        counts[trace["status"]] += 1
        counts[trace["values"]["status"]] += 1
        if any(
            k.get("recalculation", {}).get("status") == "different"
            for k in trace["values"]["cells"]
        ):
            counts["mean_disagreements"] += 1
        if trace.get("rerun", {}).get("values", {}).get("status") == "contradiction":
            counts["rerun_contradictions"] += 1
        claims.append(dict(c, trace=trace))
    return dict(
        science,
        claims=claims,
        warnings=science.get("warnings", []) + warnings,
        verification=dict(
            version=1,
            counts=dict(counts),
            integrity=integrity,
            scope="Recorded steps are declarations. Static steps are possible file accesses. Exact value checks and unweighted means do not establish independent reproduction. No project code was executed.",
        ),
    )
