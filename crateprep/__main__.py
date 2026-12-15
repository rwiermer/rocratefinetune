import argparse
import json
import sqlite3
from pathlib import Path

from .core import ReviewRequired, current, database, review, scan, summary
from .export import build, validate
from .relations import LocalModel, analyze, discover, flow
from .semantic import save, select, stored


def backend(args):
    policy = getattr(args, "policy", None)
    if policy and not getattr(args, "base", None):
        raise ValueError("--policy requires --base")
    if getattr(args, "base", None):
        from cratebench.training import AdapterModel

        return AdapterModel(args.base, args.adapter, args.cpu, policy)
    if getattr(args, "adapter", None):
        raise ValueError("--adapter requires --base")
    return LocalModel(args.model) if args.model else None


def run(args):
    if args.cmd == "reproduce":
        from .reproduce import run as reproduce

        return reproduce(args)
    if args.cmd == "assess":
        from .readiness import assess

        report = assess(args.directory, args.compare)
        from .core import META, uri, walk
        from .science import extract

        folder = args.directory.resolve()
        graph = json.loads((folder / META).read_text(encoding="utf-8"))["@graph"]
        ids = {n["@id"] for n in graph if n.get("@type") == "File"}
        inventory = {uri(f): f for f in walk(folder, (), []) if uri(f) in ids}
        from .trace import enrich

        science = extract(folder, inventory, backend(args), args.pdf)
        report["science"] = enrich(
            science, folder, inventory, graph, report, args.compare
        )
        contradictions = report["science"]["verification"]["counts"].get(
            "contradiction", 0
        )
        failed = (
            (args.fail_on_contradiction and contradictions > 0)
            or report["comparison"]["status"] in ("mismatch", "blocked")
            or any(
                c["status"] == "gap" and (args.fail_on_gap or c["id"] == "integrity")
                for c in report["checks"]
            )
        )
        return report["science"] if args.science_only else report, 3 if failed else 0
    if args.cmd == "rd":
        from .rd import inspect_r

        return inspect_r(args.directory, args.doc), 0
    if args.cmd == "validate":
        errors = validate(args.directory.resolve())
        result = {"valid": not errors, "errors": errors}
        if args.independent and not errors:
            from .independent import check

            result["independent"] = check(args.directory, offline=not args.online)
            result["valid"] = result["independent"]["valid"]
        return result, 0 if result["valid"] else 3
    state = args.state.resolve()
    if args.cmd == "scan":
        return scan(
            args.directory.resolve(),
            state,
            args.exclude,
            package_root=args.package_root,
        ), 0
    with database(state) as db:
        db.execute("BEGIN")
        sid = current(db)["id"]
        if args.cmd == "flow":
            return (discover(db, args.limit) if args.discover else flow(db)), 0
        if args.cmd == "enrich":
            if (args.resolve_dois or args.doi_cache) and not args.research:
                raise ValueError("DOI lookup requires --research")
            cache = args.doi_cache or state / "doi-cache"
            if args.research and cache.is_file():
                if args.resolve_dois:
                    raise ValueError("Online DOI lookup requires a cache directory")
                cache = json.loads(cache.read_text())
                if not isinstance(cache, dict):
                    raise ValueError("Invalid registry snapshot")
            return save(db, backend(args), args.research, cache, args.resolve_dois), 0
        if args.cmd == "relations":
            return analyze(
                db,
                args.source,
                args.target,
                backend(args),
            ), 0
        if args.cmd == "inspect":
            return {
                **summary(db),
                "enrichment": stored(db),
                "inventory": [
                    dict(r)
                    for r in db.execute(
                        "SELECT * FROM files WHERE snapshot=? ORDER BY path", (sid,)
                    )
                ],
                "evidence": [
                    dict(r)
                    for r in db.execute(
                        "SELECT * FROM evidence WHERE snapshot=? ORDER BY path,field",
                        (sid,),
                    )
                ],
            }, 0
        if args.cmd == "review":
            if args.accept is not None:
                select(db, args.accept)
            info = review(db, args.set, args.approve)
            report = stored(db)
            if report:
                info["selected"] = [
                    p for p in report["proposals"] if p["id"] in report["selected"]
                ]
            return info, 2 if info["required"] else 0
        return build(db, args.output.parent.resolve() / args.output.name), 0


def main():
    parser = argparse.ArgumentParser(
        description="Build a reviewed RO-Crate 1.2 offline"
    )
    from . import offline

    offline.add_option(parser)
    sub = parser.add_subparsers(dest="cmd", required=True)
    from .reproduce import command

    command(sub)
    quality = sub.add_parser(
        "assess", help="assess a crateprep computational crate without running it"
    )
    quality.add_argument("directory", type=Path)
    quality.add_argument(
        "--base", type=Path, help="Local Qwen base for optional passage classification"
    )
    quality.add_argument("--adapter", type=Path)
    quality.add_argument(
        "--pdf",
        action="store_true",
        help="Extract local text PDFs using optional pypdf",
    )
    quality.add_argument(
        "--science-only", action="store_true", help="Only return scientific evidence"
    )
    quality.add_argument(
        "--fail-on-contradiction",
        action="store_true",
        help="Exit 3 for exact claim/output contradictions, including unreviewed candidates",
    )
    quality.set_defaults(cpu=True, model=None)
    quality.add_argument(
        "--compare",
        type=Path,
        help="separate rerun directory with the same relative output paths",
    )
    quality.add_argument(
        "--fail-on-gap",
        action="store_true",
        help="exit 3 if any evidence gap is detected",
    )
    rd = sub.add_parser("rd", help="inspect one R data documentation page")
    rd.add_argument("directory", type=Path)
    rd.add_argument("doc")
    for name, helptext in (
        ("flow", "summarize the current snapshot’s analyzed file roles"),
        ("enrich", "prepare semantic and documentation proposals"),
        ("relations", "inspect static file access for one source"),
        ("scan", "inventory and extract rules"),
        ("inspect", "show inventory and evidence"),
        ("review", "resolve fields and approve snapshot"),
        ("build", "create a new attached crate"),
        ("validate", "check crateprep output and hashes"),
    ):
        p = sub.add_parser(name, help=helptext)
        if name != "validate":
            p.add_argument("--state", required=True, type=Path)
        if name in ("scan", "validate"):
            p.add_argument("directory", type=Path)
        if name == "validate":
            p.add_argument(
                "--independent",
                action="store_true",
                help="also run roc-validator required checks",
            )
            p.add_argument(
                "--online", action="store_true", help="allow validator network access"
            )
        if name == "enrich":
            p.add_argument(
                "--resolve-dois",
                action="store_true",
                help="send up to 12 detected DOIs to DataCite or Crossref",
            )
            p.add_argument(
                "--doi-cache",
                type=Path,
                help="cache directory or offline frozen registry JSON file",
            )
            p.add_argument(
                "--research",
                action="store_true",
                help="retrieve evidence across source types and propose static file links",
            )
        if name == "flow":
            p.add_argument(
                "--discover",
                action="store_true",
                help="analyze selected source files in the inventory using rules only",
            )
            p.add_argument("--limit", type=int, default=250)
        if name in ("enrich", "relations"):
            backend_args = p.add_mutually_exclusive_group()
            backend_args.add_argument("--model", type=Path)
            backend_args.add_argument("--base", type=Path)
            p.add_argument("--adapter", type=Path)
            p.add_argument(
                "--policy",
                type=Path,
                help="Validation thresholds, defaults to policy.json in adapter directory",
            )
            p.add_argument("--cpu", action="store_true")
        if name == "relations":
            p.add_argument("--source", required=True)
            p.add_argument("--target", action="append", required=True)
        if name == "scan":
            p.add_argument(
                "--package-root",
                action="store_true",
                help="use the root R DESCRIPTION package name and description as crate identity",
            )
            p.add_argument(
                "--exclude",
                action="append",
                default=[],
                help="relative shell pattern, repeatable",
            )
        if name == "review":
            p.add_argument(
                "--accept",
                help="replace enrichment selection with comma-separated IDs or none",
            )
            p.add_argument("--set", action="append", default=[], metavar="FIELD=VALUE")
            p.add_argument(
                "--approve",
                action="store_true",
                help="confirm all included files and resolved metadata",
            )
        if name == "build":
            p.add_argument("--output", type=Path, required=True)
    for command_parser in sub.choices.values():
        offline.add_option(command_parser)
        command_parser.set_defaults(offline=argparse.SUPPRESS)
    try:
        args = parser.parse_args()
        if offline.requested(args):
            offline.restrict()
        result, status = run(args)
    except ReviewRequired as exc:
        result, status = {"review_required": str(exc)}, 2
    except (ValueError, OSError, sqlite3.Error) as exc:
        result, status = {"error": str(exc)}, 4
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(status)


if __name__ == "__main__":
    main()
