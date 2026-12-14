"""Rebuild the archived benchmark with the new context layer and independent validator."""

import argparse
import concurrent.futures
import tempfile
from pathlib import Path

from research.corpus.crates import W, acquire, read, run


def one(job):
    r, a = job
    with tempfile.TemporaryDirectory() as d:
        result = run(r, acquire(r, a.cache, a.offline), Path(d), True, a.registry, True)
        from cratebench.learn import save

        save(a.out / (r["id"] + ".json"), result)
        return r["id"], result["external"]["valid"], len(result["extensions"])


def main():
    parser = argparse.ArgumentParser()
    for arg in ["cache", "registry", "out"]:
        parser.add_argument(arg, type=Path)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--resume", action="store_true")
    a = parser.parse_args()
    a.out.mkdir(exist_ok=a.resume, parents=True)
    if a.registry.is_file():
        a.registry = read(a.registry)
    order = {x["id"]: x["files"] for x in read(W / "verified.json")}
    todo = sorted(read(W / "projects.json"), key=lambda x: -order[x["id"]])
    with concurrent.futures.ProcessPoolExecutor(a.jobs) as pool:
        jobs = {
            pool.submit(one, (r, a)): r["id"]
            for r in todo
            if not (a.out / (r["id"] + ".json")).exists()
        }
        errors = []
        for j in concurrent.futures.as_completed(jobs):
            try:
                print(j.result(), flush=True)
            except Exception as e:
                errors.append(jobs[j])
                print(jobs[j], repr(e), flush=True)
        if errors:
            raise ValueError(errors)


if __name__ == "__main__":
    main()
