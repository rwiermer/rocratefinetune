"""Controlled regression examples, independent of the DOI evaluation."""

from pathlib import Path
import json, collections, re
from crateprep.evidence_checks import quantities, artifact_index, suggest, relation
from crateprep.science import METHOD


def examples():
    for i, (metric, unit) in enumerate(
        [
            ("temperature", "°C"),
            ("mass", "kg"),
            ("distance", "km"),
            ("speed", "m/s"),
            ("pressure", "Pa"),
            ("height", "cm"),
            ("duration", "s"),
            ("volume", "mL"),
        ],
        1,
    ):
        output = f"results/{metric}.txt"
        val = 10 * i + 1
        passage = f"We found a {metric} of {val} {unit} in {output}."
        for literal in [str(val), f"{val}.35", f"−{val}", f"{val}e-3"]:
            yield (
                "quantity",
                dict(text=f"Figure {i} shows a {metric} of {literal} {unit} in 2024."),
                [literal + " " + unit],
            )
        for target, n, u, op, expected in [
            (output, val, unit, "==", "supports"),
            (output, val + 1, unit, "==", "contradicts"),
            ("other.txt", val, unit, "==", "unrelated"),
            (output, val, "g", "==", "insufficient"),
            (output, val, unit, ">=", "insufficient"),
        ]:
            yield (
                "relation",
                dict(
                    text=passage,
                    assertion=f'assert float(Path("{target}").read_text()) {op} {n} # unit={u}',
                    raw=output,
                ),
                expected,
            )
        for kind, suffix in [("Figure", "png"), ("Table", "csv")]:
            name = f"{kind.lower()}-{i}.{suffix}"
            for paths, expected in [
                (["a/" + name], "a/" + name),
                (["a/" + name, "b/" + name], None),
                (["results/other.csv"], None),
            ]:
                yield "artifact", dict(reference=f"{kind} {i}", paths=paths), expected
    for i, (stem, detail) in enumerate(
        [
            ("We used random sampling", " with seed 42"),
            ("We filtered observations", " below a threshold of 5"),
            ("We created a training set", " using an 80% split"),
            ("We imputed missing values", " using the median"),
        ]
    ):
        for extra in ("", detail):
            yield "method", dict(text=stem + extra + "."), [i] if not extra else []


def evaluate(task, x):
    if task == "quantity":
        return [q["text"] for q in quantities(x["text"])]
    if task == "artifact":
        return suggest(
            dict(status="unresolved", reference=x["reference"]),
            artifact_index(x["paths"]),
        )
    if task == "relation":
        return relation(**x)
    return [
        i
        for i, (cue, detail, _) in enumerate(METHOD)
        if re.search(cue, x["text"], re.I) and not re.search(detail, x["text"], re.I)
    ]


if __name__ == "__main__":
    rows = []
    counts = collections.Counter()
    for task, x, y in examples():
        if evaluate(task, x) != y:
            raise ValueError(task, x, y, evaluate(task, x))
        rows.append(
            json.dumps(dict(task=task, input=x, expected=y), ensure_ascii=False)
        )
        counts[task] += 1
    (Path(__file__).parent / "evidence/controlled.jsonl").write_text(
        "\n".join(rows) + "\n"
    )
    print(counts)
