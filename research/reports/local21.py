"""Recompute paired CPU metrics from frozen predictions and evidence."""

import argparse
import json
import math
import statistics
from pathlib import Path

from cratebench.selective import FIELDS
from research.evaluation.local21 import GGUF, prompts
from research.evaluation.score import combined, read, summarize
from research.paths import DATA, MODELS, RESULTS

ARMS = (*GGUF, "base", "balanced")


def evaluate(folder):
    archive = read(MODELS / "balanced/test.json")
    reference = {(x["prompt_hash"], x["field"]): x for x in archive if x["suite"] == "uci"}
    evidence = read(DATA / "grounding.json")
    keys = sorted(prompts())
    expected = None
    for arm in ARMS:
        run = read(folder / (arm + ".json"))
        predictions = run["labels"]
        times = run["seconds"]
        if expected is None:
            expected = keys[:len(times)]
        if (not times or len(times) != len(expected) or sorted(predictions) != expected
                or run["arm"] != arm or not all(math.isfinite(t) and t > 0 for t in times)):
            raise ValueError(f"Unpaired or invalid run for {arm}")
        raw, supported, rules = [], [], []
        for key in expected:
            for field, value in zip(("domain", "method"), predictions[key], strict=True):
                if value not in FIELDS[field]:
                    raise ValueError(f"Unknown {field} label")
                row = reference[key, field]
                rules.append(dict(row, answer=row["rules"]))
                raw.append(dict(row, answer=value))
                answer = combined(row, value)
                source = "rules" if row["rules"] == answer else "matches"
                if not evidence[key][source].get(answer):
                    answer = "unknown"
                supported.append(dict(row, answer=answer))
        yield dict(
            arm=arm, prompts=len(expected), median_s=round(statistics.median(times), 4),
            p95_s=sorted(times)[math.ceil(len(times)*0.95)-1],
            peak_mib=round(run["peak_rss_kib"]/1024, 1),
            rules=summarize(rules), raw=summarize(raw), supported=summarize(supported),
            **{f: summarize([r for r in raw if r["field"] == f]) for f in ("domain", "method")},
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=RESULTS / "local21")
    print(json.dumps(list(evaluate(parser.parse_args().folder)), indent=2))
