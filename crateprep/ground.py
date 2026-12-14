"""Conservative corroboration of proposed labels and file operations."""

import ast
import re
from pathlib import Path
from .paths import value, parts, r_value

TERMS = {
    "biology": r"biolog(?:y|ical)|cellular|proteins?|enzymes?|botan(?:y|ical)|genomes?|genetic|gene expression|plants?|zoology|metabolism",
    "social science": r"social sciences?|sociology|education|population census|public opinion|elections?|social attitudes|voting|voters?|political|households?|demography",
    "physics and chemistry": r"physics|chemistry|molecules?|chemical|spectroscopy|spectra of|quantum|particles?|magnetic field|atomic|thermodynamics",
    "engineering": r"engineering|turbines?|manufacturing|industrial|machinery|vibrations?|structural load|fault detection|mechanical|electrical",
    "computer science": r"computer science|computing|algorithms?|software|computer vision|computer networks?|machine learning|neural networks?|image recognition|programming|natural language processing",
    "business": r"business|marketing|sales|retail|customers?|consumers?|purchases?|brands?|supply chains?",
    "games": r"game(?:s|play)?|chess|poker|esports|boardgame",
    "ecology": r"ecology|habitats?|populations? of|vegetation|ecosystems?|birds?|flora|fauna|pollinators?|biodiversity",
    "transport": r"transport(?:ation)?|transit|trains?|traffic|commut(?:e|ing)|air travel|passengers?|vehicles?",
    "economics": r"economic(?:s)?|income|inflation|unemployment|gross domestic product|wages?|stock prices?|monetary",
    "earth science": r"environmental|climate|rainfall|precipitation|geology|weather|meteorolog\w*|atmospheric|ocean(?:ic)?|hydrology|earthquakes?|sea surface",
    "astronomy": r"astronomy|astronomical|galaxy|stars?|planets?|cosmology|telescope|redshift|quasars?",
    "health": r"health|diseases?|diagnos(?:is|es|tic)|patients?|clinical|medical|hospital|mortality|cancer|diabetes|illness|medicine|symptoms?|treatment",
    "classification": r"classif(?:y|ication|ying|ier)|predict (?:a |the )?(?:class|category)",
    "regression": r"regression|least squares",
    "clustering": r"clustering|cluster analysis|k[- ]means",
    "field observation": r"field(?:work| surveys?| observations?| measurements?)|observations? (?:at|from) (?:field|monitoring) stations?",
    "simulation": r"simulat(?:ed|ing|ion|ions|e)|monte carlo",
    "trend analysis": r"trend analysis|trends? (?:over|in|of)|longitudinal trend",
    "index calculation": r"index (?:calculation|construction)|computing (?:an |the )?index|calculating indices",
    "data compilation": r"compiled (?:from|data)|compilation of|collated from|combined datasets?",
    "survey": r"questionnaires?|survey(?:ed|s)?|respondents?|interviews?",
}


def support(field, label, packet, origin="model"):
    from .semantic import DOMAINS, METHODS

    vocab = DOMAINS if field == "domain" else METHODS
    if label not in vocab:
        return []
    rx = (
        vocab[label]
        if origin == "rules"
        else r"\b(?:" + TERMS[label] + r")\b|(?:" + vocab[label] + ")"
    )
    citations = []
    for p in packet:
        for m in re.finditer(rx, p["text"], re.I):
            before = p["text"][max(0, m.start() - 45) : m.start()]
            if re.search(
                r"\b(?:no|not|without|neither|ignore|exclude|unrelated to)\b[^.,;:!?]{0,32}$",
                before,
                re.I,
            ):
                continue
            citations.append(dict(p, match=m[0], start=m.start(), end=m.end()))
            break
    return citations


def code_support(path, target, snippets):
    """Require the path in the file argument, never just somewhere in the window."""
    result = {}
    is_r = path.lower().endswith(".r")
    bindings = {}
    last = None
    for loc, line in snippets:
        m = re.fullmatch(r"(.*)L(\d+)", loc)
        if not m:
            continue
        pos = (m[1], int(m[2]))
        if last != (pos[0], pos[1] - 1):
            bindings = {}
        last = pos

        def add(arg, mode, bound=False):
            used = []
            if bound and arg in bindings:
                arg, ref = bindings[arg]
                used.append(ref)
            if (
                arg is None
                or arg.removeprefix("./") != target
                and str(Path(path).parent / arg) != target
            ):
                return
            for edge in mode:
                result.setdefault(edge, []).extend(
                    used + [dict(path=path, location=loc, text=line)]
                )

        if is_r:
            ass = re.fullmatch(r"""([.\w]+)\s*(?:<-|=)\s*(['"].+['"])""", line)
            if ass:
                v = r_value(ass[2], {})
                bindings = {}
                if v:
                    bindings[ass[1]] = (v, dict(path=path, location=loc, text=line))
                continue
            call = re.match(
                r"(?:[\w.]+\s*(?:<-|=)\s*)?(?:\w+::)?(read[\w.]+|write[\w.]+|saveRDS|ggsave|fread|fwrite)\s*\(",
                line,
            )
            if call:
                args = parts(line[call.end() :])
                name = call[1]
                read = name.startswith(("read", "fread"))
                idx = 0 if read or name == "ggsave" else 1
                if idx < len(args):
                    token = re.sub(r"^(?:file|path|filename)\s*=\s*", "", args[idx])
                    arg = r_value(token, {})
                    if arg is not None:
                        add(arg, "R" if read else "W")
                    elif token in bindings:
                        add(token, "R" if read else "W", True)
            bindings = {}
        else:
            try:
                tree = ast.parse(line)
            except (SyntaxError, ValueError, RecursionError):
                bindings = {}
                continue
            if len(tree.body) != 1:
                bindings = {}
                continue
            node = tree.body[0]
            if (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
            ):
                val = value(node.value, {})
                if val is not None:
                    bindings = {
                        node.targets[0].id: (
                            val,
                            dict(path=path, location=loc, text=line),
                        )
                    }
                    continue
            for call in ast.walk(node):
                if not isinstance(call, ast.Call) or not call.args:
                    continue
                name = getattr(call.func, "attr", getattr(call.func, "id", ""))
                if name in {"read_text", "read_bytes", "write_text", "write_bytes"}:
                    continue
                if re.fullmatch(
                    "(?:read_\\w+|loadtxt|genfromtxt|imread|open_dataset)", name
                ):
                    mode = "R"
                elif re.fullmatch(
                    "(?:write_\\w+|to_csv|to_parquet|to_json|to_excel|savetxt|savefig|imwrite)",
                    name,
                ):
                    mode = "W"
                else:
                    continue
                arg = call.args[0]
                if isinstance(arg, ast.Name):
                    if arg.id in bindings:
                        add(arg.id, mode, True)
                else:
                    v = value(arg, {})
                    if v is not None:
                        add(v, mode)
            bindings = {}
    return result
