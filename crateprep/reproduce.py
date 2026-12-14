"""Plan or explicitly rerun completed Python actions in isolated processes."""

from __future__ import annotations
import csv, io, json, subprocess, tempfile, time
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from . import isolation
from .core import META, uri, walk
from .readiness import assess, refs
from .claim_values import decimal, read


def stamp():
    return datetime.now(timezone.utc).isoformat()


def plan(root):
    report = assess(root)
    if (
        not report["metrics"]["recorded_actions"]
        or report["metrics"]["complete_actions"]
        != report["metrics"]["recorded_actions"]
        or any(
            c["id"] == "integrity" and c["status"] != "met" for c in report["checks"]
        )
    ):
        raise ValueError(
            "Require a valid attached crate and complete, consistent recorded actions."
        )
    files = {uri(p): p for p in walk(root, (), []) if p != META}
    graph = json.loads((root / META).read_bytes())["@graph"]
    nodes = {n["@id"]: n for n in graph}
    steps = []
    writers = {}
    for a in graph:
        if a.get("@type") != "CreateAction":
            continue

        def paths(key):
            return [files[k] for k in refs(a, key)]

        scripts = paths("instrument")
        ins = paths("object")
        outs = paths("result")
        if len(scripts) != 1 or not scripts[0].endswith(".py"):
            raise ValueError("Only single Python scripts are supported.")
        if len(ins) > 64 or len(outs) > 8:
            raise ValueError("Too many files in a step.")
        for output in outs:
            if output in writers:
                raise ValueError("Multiple writers for " + output)
            writers[output] = a
        steps.append(dict(action=a["@id"], script=scripts[0], inputs=ins, outputs=outs))
    if len(steps) > 16:
        raise ValueError("Maximum 16 steps.")
    ordered = []
    ready = set()
    while steps:
        for s in steps:
            if s["script"] in writers:
                raise ValueError("Generated scripts cannot run.")
            if any(i in writers and i not in ready for i in s["inputs"]):
                continue
            for i in s["inputs"]:
                if i in writers and datetime.fromisoformat(
                    writers[i]["endTime"]
                ) > datetime.fromisoformat(nodes[s["action"]]["startTime"]):
                    raise ValueError("Inconsistent action times.")
            ordered.append(s)
            ready.update(s["outputs"])
            steps.remove(s)
            break
        else:
            raise ValueError("Cyclic workflow.")
    used = {p for s in ordered for p in [s["script"], *s["inputs"], *s["outputs"]]}
    if sum((root / p).stat().st_size for p in used) > 128 * 1024 * 1024:
        raise ValueError("Selected files exceed 128 MiB.")
    return dict(
        descriptor_sha256=report["descriptor_sha256"],
        files={p: nodes[uri(p)]["sha256"] for p in sorted(used)},
        steps=ordered,
    )


def rules(paths, options, atol, rtol):
    a, r = decimal(atol), decimal(rtol)
    if min(a, r) < 0 or r >= 1:
        raise ValueError("Require atol >= 0 and 0 <= rtol < 1.")
    if (a or r) and not options:
        raise ValueError(
            "Specify --numeric for every file or column where tolerance is allowed."
        )
    fields = {}
    for item in options:
        path, _, field = item.partition(":")
        if path not in paths or not (
            (path.endswith(".txt") and not field)
            or (path.endswith((".csv", ".tsv")) and field)
        ):
            raise ValueError(
                "Expected a declared scalar.txt or table.csv:column output."
            )
        fields.setdefault(path, []).append(field)
    return dict(atol=str(a), rtol=str(r), columns=fields)


def check_values(first, second, path, rule):
    def parse(text):
        if path.endswith(".txt"):
            return [""], [[text.strip()]]
        it = csv.reader(
            io.StringIO(text, newline=""),
            delimiter="\t" if path.endswith(".tsv") else ",",
            strict=True,
        )
        header = next(it, [])
        if (
            not header
            or not all(header)
            or len(set(header)) != len(header)
            or len(header) > 100
        ):
            raise ValueError("Invalid header")
        rows = []
        for row in it:
            if len(row) != len(header) or len(rows) >= 10000:
                raise ValueError("Invalid rows")
            rows.append(row)
        return header, rows

    h, x = parse(first)
    g, y = parse(second)
    fields = rule["columns"][path]
    if h != g or not x or len(x) != len(y) or not set(fields) <= set(h):
        raise ValueError("Schema, row count or column mismatch")
    atol, rtol = [Fraction(decimal(rule[k])) for k in ("atol", "rtol")]
    count = 0
    for n, (a, b) in enumerate(zip(x, y), 1):
        for key, left, right in zip(h, a, b):
            if key in fields:
                count += 1
                ref, val = Fraction(decimal(left)), Fraction(decimal(right))
                if abs(val - ref) <= atol + rtol * abs(ref):
                    continue
            elif left == right:
                continue
            return dict(status="different", data_row=n, column=key)
    return dict(status="within_tolerance", checked=count)


def compare(root, dest, path, rule):
    expected = isolation.sha(root / path)
    observed = isolation.sha(dest / path)
    result = dict(
        path=path,
        expected=expected,
        observed=observed,
        byte_match=expected == observed,
        status="exact" if expected == observed else "different",
    )
    if not result["byte_match"] and path in rule["columns"]:
        try:
            result.update(
                check_values(read(root, path)[0], read(dest, path)[0], path, rule)
            )
        except (ValueError, csv.Error, ArithmeticError):
            result["reason"] = "Cannot safely compare numeric fields."
    return result


def review_claims(root, outputs):
    from .science import extract
    from .trace import enrich

    graph = json.loads((root / META).read_bytes())["@graph"]
    inventory = {uri(p): p for p in walk(root, (), []) if p != META}
    report = assess(root, outputs)
    if report["comparison"]["status"] == "blocked":
        raise ValueError("Could not inspect rerun outputs")
    science = enrich(extract(root, inventory), root, inventory, graph, report, outputs)
    return dict(
        counts=science["verification"]["counts"],
        warnings=science["warnings"],
        claims=[
            dict(
                id=c["id"],
                path=c["path"],
                line=c["line"],
                output=c["trace"].get("output"),
                original=c["trace"]["values"]["status"],
                rerun=c["trace"]
                .get("rerun", {})
                .get("values", {})
                .get("status", "unchecked"),
            )
            for c in science["claims"]
        ],
    )


def run(args):
    root = args.directory.resolve(strict=True)
    plan_data = plan(root)
    writers = {p for step in plan_data["steps"] for p in step["outputs"]}
    limits = {}
    for name, maxval in [
        ("wall_seconds", 120),
        ("cpu_seconds", 60),
        ("memory_mib", 1024),
        ("file_mib", 16),
    ]:
        v = getattr(args, name)
        if not 1 <= v <= maxval:
            raise ValueError(f"{name} must be between 1 and {maxval}")
        limits[name] = v
    rule = rules(writers, args.numeric, args.atol, args.rtol)
    result = dict(
        schema="crateprep-reproduction/1",
        status="planned",
        plan=plan_data,
        limits_per_step=limits,
        tolerance=rule,
        executions=[],
        comparisons=[],
    )
    if not args.execute:
        return result, 0
    if args.output is None:
        raise ValueError("--execute requires --output NEW_DIRECTORY")
    dest = args.output.resolve()
    if (
        dest.is_relative_to(root)
        or root.is_relative_to(dest)
        or args.output.is_symlink()
        or dest.exists()
    ):
        raise ValueError("Provide a new output directory outside the crate")
    dest.mkdir(mode=0o700)
    outputs = dest / "outputs"
    result.update(started=stamp(), status="blocked")
    try:
        result["runtime"] = isolation.preflight()
        with tempfile.TemporaryDirectory(dir=dest) as td:
            tmp = Path(td)
            stage = tmp / "snapshot"
            build = tmp / "outputs"
            build.mkdir()
            for path, digest in plan_data["files"].items():
                source = root / path
                if source.is_symlink() or not source.resolve().is_relative_to(root):
                    raise ValueError("Unsafe source path")
                target = stage / path
                target.parent.mkdir(parents=True, exist_ok=True)
                with source.open("rb") as f:
                    target.write_bytes(f.read(128 * 1024 * 1024 + 1))
                if isolation.sha(target) != digest:
                    raise ValueError("File changed during staging")
            for step in plan_data["steps"]:
                sources = {
                    x: (build if x in writers else stage) / x
                    for x in [step["script"], *step["inputs"]]
                }
                sinks = {x: build / x for x in step["outputs"]}
                for p in sinks.values():
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.touch(exist_ok=False)
                item = dict(
                    action=step["action"],
                    argv=[
                        "/usr/bin/python3",
                        "-I",
                        "-S",
                        "-B",
                        "/work/" + step["script"],
                    ],
                    inputs={k: isolation.sha(v) for k, v in sources.items()},
                    started=stamp(),
                )
                result["executions"].append(item)
                start = time.monotonic()
                code = isolation.execute(step["script"], sources, sinks, limits)
                item.update(
                    ended=stamp(),
                    elapsed_seconds=round(time.monotonic() - start, 4),
                    exit_code=code,
                )
                if code != 0 or any(
                    not p.is_file() or p.stat().st_size == 0 for p in sinks.values()
                ):
                    result["status"] = "timeout" if code is None else "failed"
                    result["reason"] = (
                        "Wall time limit"
                        if code is None
                        else "Step failed or produced an empty or missing output."
                    )
                    break
                item["outputs"] = {k: isolation.sha(v) for k, v in sinks.items()}
            else:
                if isolation.sha(root / META) != plan_data["descriptor_sha256"] or any(
                    isolation.sha(root / p) != h for p, h in plan_data["files"].items()
                ):
                    raise ValueError("Source changed during execution")
                rows = [compare(stage, build, p, rule) for p in sorted(writers)]
                result["comparisons"] = rows
                result["claim_checks"] = review_claims(root, build)
                build.rename(outputs)
                result["status"] = (
                    "mismatch"
                    if any(r["status"] == "different" for r in rows)
                    else "exact"
                    if all(r["byte_match"] for r in rows)
                    else "within_tolerance"
                )
    except (
        OSError,
        ValueError,
        RuntimeError,
        subprocess.SubprocessError,
        AttributeError,
    ) as exc:
        result.update(status="blocked", reason=str(exc))
    result["ended"] = stamp()
    (dest / "reproduction.json").write_text(json.dumps(result, indent=2) + "\n")
    if args.fail_on_contradiction and result.get("claim_checks", {}).get(
        "counts", {}
    ).get("rerun_contradictions", 0):
        return result, 3
    return result, 0 if result["status"] in (
        "exact",
        "within_tolerance",
    ) else 3 if result["status"] == "mismatch" else 4


def command(sub):
    p = sub.add_parser(
        "reproduce",
        help="Plan recorded Python steps. Only --execute starts isolated runs.",
    )
    p.add_argument("directory", type=Path)
    p.add_argument(
        "--execute",
        action="store_true",
        help="Run the declared scripts in the Linux sandbox",
    )
    p.add_argument(
        "--output", type=Path, help="New directory for outputs and reproduction.json"
    )
    for flag, default in [
        ("wall-seconds", 15),
        ("cpu-seconds", 10),
        ("memory-mib", 256),
        ("file-mib", 4),
    ]:
        p.add_argument(
            "--" + flag,
            type=int,
            default=default,
            help=f"Per-step limit (default {default})",
        )
    p.add_argument(
        "--numeric",
        action="append",
        default=[],
        help="Opt into numeric comparison for PATH.txt or PATH.csv:COLUMN (repeatable)",
    )
    p.add_argument(
        "--fail-on-contradiction",
        action="store_true",
        help="Exit 3 for exact contradictions in rerun claims",
    )
    p.add_argument("--atol", default="0")
    p.add_argument("--rtol", default="0")
