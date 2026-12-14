"""Independent templates on repositories outside the original 50. No project execution."""

import argparse
import hashlib
import json
import tempfile
from contextlib import closing
from pathlib import Path

from cratebench.public import acquire, unpack
from crateprep.core import META, database, review, scan
from crateprep.export import build
from crateprep.readiness import assess
from research.evaluation.benchmark15 import W, alarm, measure, read, status, writecsv

TESTS = {
    "missing_package": "environment",
    "missing_script": "command",
    "mislinked_data": "trace",
    "wrong_result": "trace",
    "irrelevant_check": "verification",
    "missing_guide": "command",
}


def scenario(folder, base, lang, case):
    py = lang == "python"
    doc = json.loads(base)
    graph = doc["@graph"]
    root = next(n for n in graph if n["@id"] == "./")

    def ref(p):
        return {"@id": "experiment/" + p}

    def add(p, body):
        f = folder / "experiment" / p
        f.parent.mkdir(exist_ok=True, parents=True)
        b = body.encode()
        f.write_bytes(b)
        graph.append(
            {
                **ref(p),
                "@type": "File",
                "name": f.name,
                "sha256": hashlib.sha256(b).hexdigest(),
                "contentSize": str(len(b)),
            }
        )
        root["hasPart"].append(ref(p))

    script = "stats.py" if py else "stats.R"
    add("values.csv", "3\n9\n")
    add("alternate.csv", "1\n7\n")
    add("outputs/peak.csv", "9\n")
    add("outputs/minimum.csv", "3\n")
    command = ("python3 -I " if py else "Rscript --vanilla ") + (
        "gone." + script.split(".")[1] if case == "missing_script" else script
    )
    guide = ["Run from experiment/.", "Python 3.12.2" if py else "R 4.3.2"]
    if case != "missing_guide":
        guide.append(command)
    if py:
        add(
            script,
            "import numpy as np\nx = np.loadtxt('values.csv')\nnp.savetxt('outputs/peak.csv', [x.max()],fmt='%d')\n",
        )
        add("requirements.txt", "" if case == "missing_package" else "numpy==1.26.4\n")
        add(
            "test_peak.py",
            "from pathlib import Path\ndef test_max():\n    value = Path('outputs/%s.csv').read_text()\n    assert int(value) == %d\n"
            % (("minimum", 3) if case == "irrelevant_check" else ("peak", 9)),
        )
    else:
        add(
            script,
            "library(data.table)\nx <- fread('values.csv',header=FALSE)\nfwrite(data.table(v=max(x$V1)), 'outputs/peak.csv',col.names=FALSE)\n",
        )
        if case != "missing_package":
            guide.append("Install data.table 1.15.0")
        guide.append(
            "outputs/minimum.csv must equal 3"
            if case == "irrelevant_check"
            else "outputs/peak.csv must equal 9"
        )
    add("lab_protocol.rst", "\n".join(guide))
    a = {
        "@id": "#record-exercise",
        "@type": "CreateAction",
        "name": "Synthetic maximum calculation",
        "instrument": ref(script),
        "object": ref("alternate.csv" if case == "mislinked_data" else "values.csv"),
        "result": ref(
            "outputs/minimum.csv" if case == "wrong_result" else "outputs/peak.csv"
        ),
        "actionStatus": "http://schema.org/CompletedActionStatus",
        "startTime": "2025-03-02T12:00:00Z",
        "endTime": "2025-03-02T12:01:00Z",
    }
    graph.append(a)
    root.setdefault("mentions", []).append({"@id": a["@id"]})
    (folder / META).write_text(json.dumps(doc))
    result = assess(folder)
    if status(result, "integrity") != "met":
        raise ValueError((folder, case, result["checks"][2]))
    return result


def run(cache, out, offline):
    cases = read(W.parent / "transfer15.json")
    if {r["repo"].lower() for r in cases} & {
        r["repo"].lower() for r in read(W / "projects.json")
    }:
        raise ValueError("Overlap")
    rows = []
    natural = []
    for r in cases:
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            src = t / "src"
            folder = t / "crate"
            if (
                unpack(acquire(r, cache, offline), src, r["commit"], allow_branch=True)
                != r["tree_sha256"]
            ):
                raise ValueError(r["repo"])
            info = scan(src, t / "state")
            with closing(database(t / "state")) as db:
                review(
                    db,
                    [
                        "name=Test only",
                        "description=Test only",
                        "datePublished=2000-01-01",
                        "license=Test only",
                    ],
                    True,
                )
                build(db, folder)
            if (folder / "experiment").exists():
                raise ValueError("Collision")
            base = (folder / META).read_bytes()
            baseline = assess(folder)
            natural.append(
                dict(
                    repo=r["repo"],
                    commit=r["commit"],
                    files=info["files"],
                    **{c["id"]: c["status"] for c in baseline["checks"]},
                )
            )
            for lang in ["python", "R"]:
                control = scenario(folder, base, lang, "control")
                for case, target in TESTS.items():
                    result = scenario(folder, base, lang, case)
                    a = status(control, target)
                    b = status(result, target)
                    rows.append(
                        dict(
                            repo=r["repo"],
                            lang=lang,
                            case=case,
                            target=target,
                            before=a,
                            after=b,
                            new_alarm=int(alarm(b) and not alarm(a)),
                        )
                    )
                import shutil

                shutil.rmtree(folder / "experiment")
    out.mkdir(exist_ok=True, parents=True)
    writecsv(out / "transfer.csv", rows)
    writecsv(out / "transfer-baseline.csv", natural)
    summary = {
        k: measure([r for r in rows if r["lang"] == k or k == "all"])
        for k in ("python", "R", "all")
    }
    (out / "transfer.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(summary)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cache", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--offline", action="store_true")
    a = p.parse_args()
    run(a.cache, a.out, a.offline)
