"""Reproduce the project manifests and contrasted, source-located flow excerpts."""

import csv
import hashlib
import json
import re
import zipfile
from pathlib import Path

from cratebench.learn import digest
from crateprep.relations import supported
from research.paths import DATA

PROJECTS = {
    "Pakillo/exclosures-Almoraima": (
        "R/internal.R",
        "data-raw/sitenames.csv",
        "analyses/EDA.pdf",
        "MIT",
    ),
    "benmarwick/datacitation": (
        "analysis/paper/paper.Rmd",
        "analysis/data/raw_data/email_survey.csv",
        "analysis/figures/citation_time_series_plot.png",
        "MIT",
    ),
    "cboettig/noise-phenomena": (
        "appendixA/appendixA.Rmd",
        "appendixA/gillespie.csv",
        "appendixA/appendixA.pdf",
        "CC-BY-4.0",
    ),
    "joeroe/VarnaDietClustering": (
        "varna_diet_clustering.R",
        "data/varna_human_isotopes.xlsx",
        "figures/fig1.eps",
        "MIT",
    ),
    "joeroe/ZagrosC14": (
        "analysis/zagros_c14_analysis.Rmd",
        "analysis/data/zagros_c14.csv",
        "analysis/figures/c14_periods_all.png",
        "MIT",
    ),
    "mtorun0x7cd/thesis-fentwums-container-extension": (
        "evaluation/benchmarking_suite/aggregate.py",
        "evaluation/benchmarking_suite/results/linux-amd64/lifecycle_floor.json",
        "evaluation/benchmarking_suite/results/figures/time_linux-amd64.png",
        "MIT",
    ),
    "nevrome/IfriElBaroud": (
        "code/attribution_calculation.R",
        "data/corners_excavation_squares_CampaignIB2015.csv",
        "index.html",
        "MIT",
    ),
    "stonerlab/PIQSD-SingleSpinBz": (
        "python/figure1.py",
        "figures/figure1_data/analytic_quantum_solution_s0.5.tsv",
        "figures/figure1.pdf",
        "MIT",
    ),
    "zambujo/genderpositive": (
        "analysis/Report.Rmd",
        "data/clean_counts.Rds",
        "index.html",
        "CC-BY-4.0",
    ),
}
FILE = re.compile(
    r"""["'`{]([./\w -]+\.(?:png|csv|rds|xlsx|eps|pdf|tsv|py|rmd|r))["'`}]""", re.I
)
READ = re.compile(
    r"\b(?:read_csv|read\.csv|read_xlsx|read_rds|readRDS|readPNG|include_graphics)\("
)
WRITE = re.compile(r"\b(?:write_csv|write\.csv|write_rds|save_plot|ggsave|savefig)\(")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def build(folder):
    inventory = []
    rows = []
    seen = set()
    for repo, (code, data, result, license) in PROJECTS.items():
        slug = repo.replace("/", "__")
        p = folder / (slug + ".zip")
        z = zipfile.ZipFile(p)
        rev = z.comment.decode()
        assert re.fullmatch("[a-f0-9]{40}", rev)
        files = {n.partition("/")[2]: n for n in z.namelist() if not n.endswith("/")}

        def read(name):
            return z.read(files[name])

        def url(name):
            return f"https://github.com/{repo}/blob/{rev}/{name}"

        notice = DATA / "sources/notices" / slug
        notice.mkdir(parents=True, exist_ok=True)
        for name in ("LICENSE", "LICENSE.md", "DESCRIPTION"):
            if name in files and (
                name != "DESCRIPTION"
                or "LICENSE" in files
                and len(read("LICENSE")) < 250
            ):
                content = read(name)
                if name == "DESCRIPTION":
                    content = b"\n".join(
                        l for l in content.splitlines() if l.startswith(b"License:")
                    )
                (notice / name).write_bytes(content)
        for role, name in zip(
            ("code", "data", "result", "documentation"),
            (code, data, result, "README.md"),
        ):
            blob = read(name)
            assert len(blob) > 0
            inventory.append(
                dict(
                    project=repo,
                    revision=rev,
                    role=role,
                    path=name,
                    bytes=len(blob),
                    sha256=sha(blob),
                    url=url(name),
                    source_license=license,
                )
            )
        candidates = sorted(
            s
            for s in files
            if s.lower().endswith(
                (".csv", ".tsv", ".png", ".pdf", ".xlsx", ".rds", ".json", ".eps")
            )
            and "renv/" not in s
            and not s.startswith(".")
        )

        def emit(location, refs, target, answer, kind):
            e = dict(target=target, snippets=refs)
            if digest(e) in seen:
                return
            seen.add(digest(e))
            rows.append(
                dict(
                    id="comp-" + digest(e)[:16],
                    project=repo,
                    revision=rev,
                    location=location,
                    url=url(location),
                    origin="github",
                    source_sha256=sha(read(location)),
                    notice="sources/notices/" + slug,
                    task="flow",
                    answer=answer,
                    evidence=e,
                    kind=kind,
                    eligible=supported(target, refs),
                )
            )

        for location in sorted(files):
            if not (
                location.lower().endswith((".py", ".r", ".rmd", ".qmd"))
                or location == "README.md"
            ) or location.startswith(("renv/", "scripts/", ".")):
                continue
            if repo.startswith("mtorun") and location != code:
                continue
            lines = read(location).decode(errors="replace").splitlines()
            calls = []
            for j, text in enumerate(lines, 1):
                line = text.strip()
                if (
                    not line
                    or len(line) > 180
                    or line.startswith("#")
                    or "@" in line
                    or "http" in line
                ):
                    continue
                for m in FILE.finditer(line):
                    name = Path(m[1]).name
                    paths = [k for k in files if Path(k).name == name]
                    if len(paths) != 1:
                        continue
                    target = paths[0]
                    refs = [["L" + str(j), line]]
                    if (
                        location == "README.md"
                        and "`" in line
                        and not re.search(r"\w+\(", line)
                    ):
                        emit(location, refs, target, "none", "documentation-mention")
                        continue
                    if re.match(r"^print\(", line) and not READ.search(line):
                        emit(location, refs, target, "none", "display")
                        continue
                    mode = (
                        "read"
                        if READ.search(line)
                        else "write"
                        if WRITE.search(line)
                        else None
                    )
                    if not mode or location == "README.md":
                        continue
                    emit(location, refs, target, mode, "literal")
                    calls.append((target, refs[0], mode))
                    # An actual sibling from the same commit, absent from this operation.
                    alternatives = [k for k in candidates if Path(k).name not in line]
                    if alternatives:
                        other = min(
                            alternatives,
                            key=lambda x: (
                                Path(x).suffix != Path(target).suffix,
                                digest([x, line]),
                            ),
                        )
                        emit(location, refs, other, "none", "sibling-contrast")
            for name in sorted({x[0] for x in calls}):
                pair = [x for x in calls if x[0] == name]
                if {x[2] for x in pair} == {"read", "write"}:
                    emit(
                        location,
                        [x[1] for x in pair],
                        name,
                        "both",
                        "paired-operations",
                    )
    with (DATA / "sources/projects.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=inventory[0])
        writer.writeheader()
        writer.writerows(inventory)
    (DATA / "sources/compendia.jsonl").write_text(
        "".join(json.dumps(x) + "\n" for x in rows)
    )
    from collections import Counter

    print(
        Counter(r["kind"] for r in rows),
        Counter(r["project"] for r in rows),
        sum(x["eligible"] and x["answer"] == "none" for x in rows),
    )


if __name__ == "__main__":
    build(Path("raw9/code"))
