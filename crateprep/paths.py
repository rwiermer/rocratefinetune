"""Bounded symbolic path resolution. No imports, eval, or function execution from a project."""

import ast
import posixpath
import re

READ = {"read_csv", "read_table", "read_parquet", "read_excel", "loadtxt", "genfromtxt"}
WRITE = {"to_csv", "to_parquet", "savetxt", "to_excel", "savefig", "to_json"}


def join(parts, sep=True):
    if (
        not parts
        or any(not isinstance(p, str) for p in parts)
        or sum(map(len, parts)) > 4000
    ):
        return None
    return posixpath.join(*parts) if sep else "".join(parts)


def value(node, env, depth=0):
    if depth > 12:
        return None

    def resolve(x):
        return value(x, env, depth + 1)

    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return env.get(node.id)
    if (
        isinstance(node, ast.Call)
        and not node.keywords
        and ast.unparse(node.func)
        in {
            "Path",
            "pathlib.Path",
            "os.path.join",
            "posixpath.join",
        }
    ):
        return join([resolve(arg) for arg in node.args])
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.Add)):
        return join(
            [resolve(node.left), resolve(node.right)], isinstance(node.op, ast.Div)
        )
    if isinstance(node, ast.JoinedStr):
        return join(
            [
                resolve(x.value)
                if isinstance(x, ast.FormattedValue)
                and x.conversion == -1
                and x.format_spec is None
                else resolve(x)
                for x in node.values
            ],
            False,
        )
    return None


def access(call, env):
    name = getattr(call.func, "attr", getattr(call.func, "id", ""))
    kw = {k.arg: k.value for k in call.keywords}
    first = (
        call.args[0]
        if call.args
        else kw.get("file")
        or kw.get("filepath_or_buffer")
        or kw.get("path_or_buf")
        or kw.get("fname")
    )
    instance = call.func.value if isinstance(call.func, ast.Attribute) else None
    receiver = value(instance, env)
    if name in READ | WRITE:
        return value(first, env), "R" if name in READ else "W"
    if name in {"write_bytes", "write_text", "read_bytes", "read_text"}:
        return receiver, "R" if name.startswith("read") else "W"
    if name == "open":
        idx = 0 if receiver else 1
        mode = value(
            call.args[idx]
            if len(call.args) > idx
            else kw.get("mode", ast.Constant("r")),
            env,
        )
        if mode and re.fullmatch(r"[rawx][bt+]{0,2}", mode):
            return receiver or value(
                first, env
            ), "B" if "+" in mode else "R" if mode.startswith("r") else "W"
    return None, None


def python_calls(text):
    try:
        tree = ast.parse(text)
    except (ValueError, SyntaxError, RecursionError):
        return
    functions = {fn.name: fn for fn in tree.body if isinstance(fn, ast.FunctionDef)}
    budget = 30000
    seen = set()

    def block(body, env, stack=()):
        nonlocal budget
        for stmt in body:
            if budget <= 0:
                return
            budget -= 1
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                shadow = env.copy()
                if hasattr(stmt, "args"):
                    for param in (
                        stmt.args.posonlyargs + stmt.args.args + stmt.args.kwonlyargs
                    ):
                        shadow.pop(param.arg, None)
                yield from block(stmt.body, shadow, stack)
                continue
            scopes = [stmt]
            branches = []
            if isinstance(
                stmt, (ast.If, ast.For, ast.While, ast.Try, ast.With, ast.AsyncWith)
            ):
                scopes = [v.context_expr for v in getattr(stmt, "items", [])]
                branches = [
                    getattr(stmt, name, []) for name in ("body", "orelse", "finalbody")
                ]
                branches.extend(h.body for h in getattr(stmt, "handlers", []))
                for branch in branches:
                    yield from block(branch, env.copy(), stack)
                for x in ast.walk(stmt):
                    if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store):
                        env.pop(x.id, None)
            for scope in scopes:
                for call in ast.walk(scope):
                    if not isinstance(call, ast.Call):
                        continue
                    target, mode = access(call, env)
                    if target and mode:
                        loc = ">".join(map(str, (*stack, call.lineno)))
                        result = (target, mode, loc)
                        if result not in seen:
                            seen.add(result)
                            yield result
                    fn = functions.get(getattr(call.func, "id", None))
                    if fn and len(stack) < 2 and call.lineno not in stack:
                        params = fn.args.posonlyargs + fn.args.args
                        bound = {p.arg: None for p in params + fn.args.kwonlyargs}
                        bound.update(
                            {p.arg: value(a, env) for p, a in zip(params, call.args)}
                        )
                        bound.update(
                            {
                                k.arg: value(k.value, env)
                                for k in call.keywords
                                if k.arg in bound
                            }
                        )
                        if any(bound.values()):
                            yield from block(
                                fn.body, env | bound, (*stack, call.lineno)
                            )
            if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                val = value(stmt.value, env)
                for target in getattr(stmt, "targets", []) or [stmt.target]:
                    if isinstance(target, ast.Name):
                        env[target.id] = val
            elif isinstance(stmt, ast.AugAssign) and isinstance(stmt.target, ast.Name):
                env.pop(stmt.target.id, None)

    try:
        yield from block(tree.body, {})
    except RecursionError:
        return


def parts(text):
    args = []
    depth = 0
    quote = None
    start = 0
    for i, c in enumerate(text):
        if quote:
            if c == quote and text[i - 1] != chr(92):
                quote = None
        elif c in ("'", '"'):
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            if depth == 0:
                args.append(text[start:i].strip())
                return args
            depth -= 1
        elif c == "," and depth == 0:
            args.append(text[start:i].strip())
            start = i + 1
    return args + [text[start:].strip()]


def r_value(expr, env, depth=0):
    if depth > 8:
        return None
    expr = expr.strip()
    if re.fullmatch(r"""'[^']*'|"[^"]*" """.strip(), expr):
        return expr[1:-1].replace(chr(92) * 2, "/")
    match = re.fullmatch(r"(file\.path|here::here|here|paste0)\((.*)\)", expr)
    if match:
        return join(
            [r_value(a, env, depth + 1) for a in parts(match[2])], match[1] != "paste0"
        )
    return env.get(expr)


def r_calls(text):
    env = {}
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith(("}", "if ", "for ")):
            env.clear()
        rx = r"(?<![\w.])(read[._](?:csv|tsv|table)|fread|write[._](?:csv|tsv|table)|fwrite|readRDS|saveRDS|ggsave|read_rds|write_rds)\s*\("
        match = re.search(rx, line)
        if match and not any(c in line[: match.start()] for c in ("'", '"', "#")):
            mode = (
                "W" if "write" in match[1] or match[1] in ("saveRDS", "ggsave") else "R"
            )
            args = parts(line[match.end() :])
            named = [
                re.sub(r"^file(?:name)?\s*=\s*", "", arg)
                for arg in args
                if re.match(r"file(?:name)?\s*=", arg)
            ]
            pos = 1 if mode == "W" and match[1] != "ggsave" else 0
            expr = named[0] if named else args[pos] if len(args) > pos else ""
            val = r_value(expr, env)
            if val:
                yield val, mode, n
        assignment = re.match(r"([\w.]+)\s*(?:<-|=)\s*(.+)", line)
        if assignment:
            env[assignment[1]] = r_value(assignment[2], env)
