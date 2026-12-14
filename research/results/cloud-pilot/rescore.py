"""Audit the fixed pilot from repository data. No inference or network required."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def pinned(path, checksum):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != checksum:
        raise ValueError(f"Pilot input changed: {path}")
    return json.loads(raw)


def grounded(row, prediction, evidence):
    """Apply identical rule precedence and citation checks, without thresholds."""
    rule = row["rules"]
    if not row["eligible"] or rule not in ("unknown", "none"):
        prediction = rule
    if prediction in ("unknown", "none"):
        return prediction
    source = "rules" if rule == prediction else "matches"
    if evidence[source].get(prediction):
        return prediction
    return "none" if row["field"] == "access" else "unknown"


def compare(rows, cloud, evidence):
    seen = set()
    groups = defaultdict(list)
    for row in rows:
        key, field = row["prompt_hash"], row["field"]
        if (key, field) in seen:
            raise ValueError("Duplicate prompt and field")
        seen.add((key, field))
        local, remote = row["prediction"], cloud[key][field]
        item = (row["gold"], row["rules"], local, remote,
                grounded(row, local, evidence[key]), grounded(row, remote, evidence[key]))
        groups[row["suite"], field].append(item)
        groups["all", field].append(item)
        groups["all", "pooled"].append(item)
    if seen != {(k, f) for k, labels in cloud.items() for f in labels}:
        raise ValueError("Unpaired predictions")
    return groups


def main():
    rows = pinned(ROOT / "models/balanced/test.json",
                  "7db0371ef5191b6a29132d8532598d1231f43986c0d8254e89c9398da8f77878")
    cloud = pinned(HERE / "cloud.json",
                   "563faff065396d0208777e5eceaa40ced00910c7b83a924c71a5c21fe6c8745b")
    evidence = pinned(ROOT / "research/data/grounding.json",
                      "5e811b4346d704939d5ca8250085e6768e1ffa8d82b968e673ddcd8476292fb2")
    for group, items in sorted(compare(rows, cloud, evidence).items()):
        known = [r for r in items if r[0] != "unknown"]
        print(*group, len(known), "scored,", len(items) - len(known), "unscored")
        for i, method in enumerate(("rules", "local", "cloud", "local+evidence",
                                    "cloud+evidence"), 1):
            correct = sum(r[i] == r[0] for r in known)
            missing = sum(r[i] == "unknown" for r in known)
            extra = sum(r[i] != "unknown" and r[0] == "unknown" for r in items)
            print(method, correct, "correct,", len(known) - correct - missing,
                  "wrong,", missing, "abstentions,", extra, "unscored suggestions")
        for a, b in ((2, 3), (4, 5)):
            print("Local only / cloud only",
                  sum(r[a] == r[0] != r[b] for r in known),
                  sum(r[b] == r[0] != r[a] for r in known))


if __name__ == "__main__":
    main()
