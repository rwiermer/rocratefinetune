"""Public metadata only. Download project archives separately for inspection."""

import json
import subprocess
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from research.paths import DATA


def get(term):
    path = Path("raw9/metadata") / (term + ".json")
    if path.exists():
        return
    params = urllib.parse.urlencode(
        {
            "query": 'titles.title:"' + term + '"',
            "resource-type-id": "dataset",
            "page[size]": 100,
        }
    )
    rc = subprocess.run(
        [
            "curl",
            "-fsSL",
            "--max-time",
            "60",
            "--retry",
            "1",
            "-o",
            str(path) + ".part",
            "https://api.datacite.org/dois?" + params,
        ]
    )
    if not rc.returncode:
        Path(str(path) + ".part").replace(path)
    else:
        print("Failed", term, flush=True)
    time.sleep(0.25)


if __name__ == "__main__":
    Path("raw9/metadata").mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(5) as pool:
        list(
            pool.map(
                get,
                [
                    t
                    for v in json.loads((DATA / "topics.json").read_text()).values()
                    for t in v.split("|")
                ],
            )
        )
