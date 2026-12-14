"""Static workflow evidence. Never execute commands, import a project or follow paths from its text."""

import ast
import posixpath
import re
import shlex
import sys
from itertools import islice
from pathlib import PurePosixPath as P

from .paths import python_calls, r_calls

ALIASES = {
    "PIL": "pillow",
    "sklearn": "scikit-learn",
    "yaml": "pyyaml",
    "cv2": "opencv-python",
    "bs4": "beautifulsoup4",
    "Bio": "biopython",
    "skimage": "scikit-image",
    "fitz": "pymupdf",
    "dateutil": "python-dateutil",
}
LOCK = {
    "uv.lock",
    "poetry.lock",
    "renv.lock",
    "pipfile.lock",
    "conda-lock.yml",
    "manifest.toml",
    "package-lock.json",
    "yarn.lock",
    "cargo.lock",
}
ENV = {
    "environment.yml",
    "environment.yaml",
    "pyproject.toml",
    "description",
    "dockerfile",
    "project.toml",
    "package.json",
    "pom.xml",
    "pipfile",
    "setup.cfg",
    "setup.py",
    "conda.yml",
}
RUNTIME = re.compile(
    r"\b(?:python|r|julia|java|node)\s*(?:version\s*|={1,2}|v)?\d+\.\d+(?:\.\d+)?\b",
    re.I,
)
CRITERION = re.compile(
    r"\b(?:expect(?:ed)?|must (?:be|equal|match)|should (?:be|equal|match)|tolerance|rtol|atol|sha256(?:sum)?|assert_allclose|diff)\b",
    re.I,
)
PARAM = re.compile(
    r"\b(?:seed|set\.seed|parameters?|random_state|deterministic)\b", re.I
)


def content(folder, path, limit=65536):
    with (folder / path).open("rb") as f:
        raw = f.read(limit + 1)
    if b"\0" in raw:
        return ""
    return raw[:limit].decode("utf-8-sig", "replace")


def resolve(token, parent, paths):
    # Compare against inventory strings only, including paths relative to script or crate root.
    if not token or token.startswith(("/", "~")):
        return set()
    return {
        p
        for p in (
            posixpath.normpath(token),
            posixpath.normpath(posixpath.join(parent, token)),
        )
        if p in paths
    }


def parsed(text):
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return None


def imports(script, text, paths):
    if script.lower().endswith(".r"):
        return {
            k: k
            for k in re.findall(
                r"(?m)^\s*(?:library|require)\s*\(\s*['\"]?([\w.]+)", text
            )
            if k
            not in {
                "base",
                "stats",
                "graphics",
                "utils",
                "methods",
                "datasets",
                "grDevices",
            }
        }
    if not script.endswith(".py"):
        return {}
    tree = parsed(text)
    if tree is None:
        return {}
    found = {}
    for n in ast.walk(tree):
        names = []
        if isinstance(n, ast.Import):
            names = [a.name for a in n.names]
        if isinstance(n, ast.ImportFrom) and n.module and not n.level:
            names = [n.module]
        for name in names:
            key = name.split(".")[0]
            if key in sys.stdlib_module_names or key == "__future__":
                continue
            if any(
                resolve(s, str(P(script).parent), paths)
                for s in (
                    key + ".py",
                    key + "/__init__.py",
                    "src/" + key + "/__init__.py",
                )
            ):
                continue
            found[key] = f"{script}:L{n.lineno}"
    return found


def command(line):
    s = re.sub(r"^\s*(?:[$>]\s*|[-*] )?", "", line).strip(chr(96))
    r_command = re.match(
        r"""(?:rmarkdown::render|source|knitr::knit)\s*\(\s*(?:input\s*=\s*)?(['"])(.+?)\1""",
        s,
    )
    if r_command:
        return r_command[2]
    if not re.match(
        r"(?i)^(?:python[\d.]*|rscript|bash|sh|julia|make|nextflow|snakemake|quarto|jupyter|snakemake|docker|\./)",
        s,
    ):
        return
    try:
        args = shlex.split(s, comments=True)
    except ValueError:
        return
    if not args:
        return
    if args[0].startswith("./"):
        return args[0]
    if re.fullmatch(r"python[0-9.]*|rscript|bash|sh|julia", args[0], re.I):
        for arg in args[1:]:
            if arg in ("-c", "-m", "-e"):
                return
            if arg.startswith("-"):
                continue
            if re.search(r"\.(py|r|sh|jl)$", arg, re.I):
                return arg
            return
    if args[0] == "make" or (
        args[0] in ("nextflow", "snakemake", "quarto", "jupyter", "docker")
        and len(args) > 1
    ):
        return ""


def test_targets(text):
    """Recognize direct assertions on output reads and simple local variable chains."""
    tree = parsed(text)
    if tree is None:
        return []
    results = []

    def block(body):
        env = {}
        for stmt in body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                block(stmt.body)
                continue
            expr = getattr(stmt, "value", None)
            if isinstance(stmt, ast.Assert):
                expr = stmt.test
            if expr is None:
                continue
            names = set()
            for node in ast.walk(expr):
                if isinstance(node, ast.Name):
                    names.update(env.get(node.id, ()))
                if isinstance(node, ast.Call):
                    fun = getattr(node.func, "attr", getattr(node.func, "id", ""))
                    if fun in (
                        "open",
                        "read_text",
                        "read_bytes",
                        "read_csv",
                        "read_table",
                        "read_json",
                        "loadtxt",
                        "Path",
                    ):
                        names.update(
                            x.value
                            for x in ast.walk(node)
                            if isinstance(x, ast.Constant) and isinstance(x.value, str)
                        )
            if isinstance(stmt, ast.Assign):
                for t in stmt.targets:
                    if isinstance(t, ast.Name):
                        env[t.id] = names
            if (
                isinstance(stmt, ast.Assert)
                and isinstance(expr, ast.Compare)
                or isinstance(expr, ast.Call)
                and getattr(expr.func, "attr", getattr(expr.func, "id", "")).startswith(
                    (
                        "assertEqual",
                        "assertAlmostEqual",
                        "assert_allclose",
                        "assert_frame_equal",
                    )
                )
            ):
                results.extend((name, stmt.lineno) for name in sorted(names))

    block(tree.body)
    return results


def linked(line, outs):
    if not CRITERION.search(line):
        return False
    if not outs:
        return True
    for target in outs:
        name = P(target).name
        if re.search(
            r"(?<![\w.-])" + re.escape(name) + r"(?![\w-])", line
        ) and re.search(
            r"\d|['\"]\w+['\"]|\b(?:true|false|diff)\b", line.replace(name, ""), re.I
        ):
            return True
    return False


def analyze(folder, files, actions, refs):
    paths = set(files.values())
    scopes = []
    for action in actions:
        for i in refs(action, "instrument"):
            if i in files:
                scopes.append(
                    (
                        action["@id"],
                        files[i],
                        {files[k] for k in refs(action, "object") if k in files},
                        {files[k] for k in refs(action, "result") if k in files},
                    )
                )
    docs = {}
    manifests = {}
    tests = {}
    limited = False
    parents = {str(P(script).parent) for _, script, _, _ in scopes}
    for path in sorted(
        paths, key=lambda v: (str(P(v).parent) not in parents, v.count("/"), v)
    ):
        p = P(path)
        name = p.name.lower()
        if len(docs) + len(manifests) + len(tests) >= 160:
            limited = True
            break
        if name in ENV | LOCK or (
            name.startswith("requirements") and name.endswith((".txt", ".in"))
        ):
            manifests[path] = re.sub(r"(?m)#.*$", "", content(folder, path))
        elif name.endswith(".py") and (
            name.startswith("test_") or name.endswith("_test.py")
        ):
            tests[path] = test_targets(content(folder, path))
        elif (
            p.suffix.lower()
            in {
                ".md",
                ".markdown",
                ".rst",
                ".txt",
                ".adoc",
                ".qmd",
                ".rmd",
                ".org",
                ".sh",
            }
            or not p.suffix
        ):
            body = content(folder, path)
            if body:
                docs[path] = body
    rows = list(
        islice(
            (
                (path, line[:1500], f"{path}:L{i}  {line.strip()[:170]}")
                for path, body in docs.items()
                for i, line in enumerate(body.splitlines(), 1)
                if line.strip()
            ),
            30001,
        )
    )
    if len(rows) > 30000:
        limited = True
        rows.pop()
    commands = [
        (path, cmd, src)
        for path, line, src in rows
        if (cmd := command(line)) is not None
    ]
    if not scopes:
        scripts = sorted(
            {
                s
                for p, c, _ in commands
                for s in resolve(c, str(P(p).parent), paths)
                if s.lower().endswith((".py", ".r"))
            }
        )
        scopes = [(None, s, set(), set()) for s in scripts] or [
            (None, "", set(), set())
        ]
    gaps = {k: [] for k in ("command", "environment", "verification", "parameters")}
    evidence = {k: [] for k in gaps}
    conflicts = {}
    notes = []
    if len(scopes) > 64:
        limited = True
    for aid, script, ins, outs in scopes[:64]:
        parent = str(P(script).parent)

        def local(p):
            return not script or str(P(p).parent) == parent

        def relevant(p, body):
            return local(p) or script in body or any(o in body for o in outs)

        selected = {p for p, b in docs.items() if relevant(p, b)}
        nearby = [(line, src) for p, line, src in rows if p in selected]
        valid = []
        broken = []
        for p, c, src in commands:
            if p not in selected:
                continue
            matched = resolve(c, str(P(p).parent), paths) | resolve(c, parent, paths)
            if c and not matched and not re.search(r"[$*<>{}]", c):
                broken.append("Missing script · " + src)
            elif (not c and local(p)) or (
                matched and (not script or script in matched)
            ):
                valid.append(src)
        if not valid:
            gaps["command"].extend(
                broken or [f"{script or 'Project'} · No resolved invocation found"]
            )
        evidence["command"].extend(valid + broken)
        related = {
            p: b
            for p, b in manifests.items()
            if not script or P(p).parent in P(script).parents
        }
        versions = [src for line, src in nearby if RUNTIME.search(line)]
        versions.extend(
            p
            for p, b in related.items()
            if (P(p).name.lower() in LOCK and len(b) > 8) or RUNTIME.search(b)
        )
        if not versions:
            gaps["environment"].append(
                f"{script or 'Project'} · No runtime version or lockfile found"
            )
        evidence["environment"].extend(versions + list(related))
        declarations = (
            "\n".join(
                [
                    *related.values(),
                    *(
                        line
                        for line, _ in nearby
                        if re.search(
                            r"(?i)\b(?:install|dependencies|requires|packages|conda|pip)\b|==|>=|~=|::",
                            line,
                        )
                    ),
                ]
            )
            .lower()
            .replace("_", "-")
        )
        if script and script.lower().endswith((".py", ".r")):
            text = content(folder, script, 262144)
            for mod, where in imports(script, text, paths).items():
                pkg = ALIASES.get(mod, mod).lower().replace("_", "-")
                if not re.search(
                    r"(?<![\w.-])" + re.escape(pkg) + r"(?![\w.-])", declarations
                ):
                    gaps["environment"].append(
                        f"{where} · import {mod} has no detected declaration for {pkg}"
                    )
                else:
                    evidence["environment"].append(f"{where} · {mod} → {pkg}")
            if aid:
                try:
                    for raw, mode, line in (
                        python_calls if script.endswith(".py") else r_calls
                    )(text):
                        candidates = resolve(raw, parent, paths)
                        if len(candidates) != 1:
                            continue
                        for flag, role, known in [
                            ("R", "input", ins),
                            ("W", "output", outs),
                        ]:
                            if mode not in (flag, "B"):
                                continue
                            detail = (
                                f"{script}:L{line} · {role} {next(iter(candidates))}"
                            )
                            if known and not candidates & known:
                                conflicts.setdefault(aid, []).append(
                                    "Undeclared " + detail
                                )
                            else:
                                notes.append(detail)
                except (ValueError, RecursionError, SyntaxError):
                    limited = True
        evidence["parameters"].extend(src for line, src in nearby if PARAM.search(line))
        for target in sorted(outs) or [None]:
            hits = [
                src
                for line, src in nearby
                if linked(line, {target} if target else set())
            ]
            for p, items in tests.items():
                for raw, lineno in items:
                    matches = resolve(raw, str(P(p).parent), paths) | resolve(
                        raw, parent, paths
                    )
                    if target in matches if target else bool(matches):
                        hits.append(f"{p}:L{lineno} · assertion referencing {raw}")
            if not hits:
                gaps["verification"].append(
                    f"{target or script or 'Project'} · No linked expected value or assertion found"
                )
            evidence["verification"].extend(hits)
    if limited:
        notes.append("Static analysis budget reached. Check remaining files manually.")
    return (
        {
            k: (
                "gap" if gaps[k] else "review",
                list(dict.fromkeys(gaps[k] + evidence[k])),
            )
            for k in gaps
        },
        conflicts,
        notes,
    )
