"""Run only the included fictional stations example and record the process outcome."""

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def now():
    return datetime.now(timezone.utc).isoformat()


if __name__ == "__main__":
    base = Path(__file__).resolve().parents[1] / "examples/recorded"
    start = now()
    rc = subprocess.run([sys.executable, "-I", "analysis.py"], cwd=base).returncode
    action = dict(
        name="Compute station means",
        instrument="analysis.py",
        inputs=["data/temperatures.csv"],
        outputs=["results/means.csv"],
        startTime=start,
        endTime=now(),
        exitCode=rc,
        status="completed" if rc == 0 else "failed",
    )
    (base / "workflow-run.json").write_text(
        json.dumps(dict(schema="crateprep-run/1", runs=[action]), indent=2)
    )
    sys.exit(rc)
