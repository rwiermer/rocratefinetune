# Continue Crate Studio in Codex

The repository starts with a verified release snapshot tagged v0.19.0. Earlier development history is documented in the release files. The next commit adds Codex working notes. The prepared import targets https://github.com/rwiermer/rocratefinetune.git.

## Start here

Use Python 3.11 or newer. On macOS or Linux, from this directory run

~~~sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m unittest -q
crateprep assess science/example-crate --science-only
crateprep-web
~~~

The baseline has 188 tests. The desktop browser application runs locally. Optional Qwen model downloads and training dependencies are described in README.md. Adapter weights and cached features are included. The large base models are separate downloads.

## Working map

| Area | Entry points |
|---|---|
| CLI, extraction and export | crateprep/__main__.py, core.py, export.py |
| Web review and human edits | crateprep/web.py, crateprep/studio/ |
| Provenance and reproducibility | crateprep/readiness.py, workflow_checks.py, trace.py, claim_values.py, VERIFICATION.md |
| Scientific claims and classifier | crateprep/science.py, evidence_adapter.py, FULLTEXT.md |
| Training and evaluation | cratebench/, train18.py, articles/, evidence/, BENCHMARK.md |
| Two-step synthetic example | verification/crate and verification/rerun |

The 0.18 classifier remains active in 0.19. Labels are provisional. The project pilot found 15 of 28 findings. Keep model disagreements visible. The 75 reserved passages still require independent human review.

## Proposed next milestone

Version 0.20 would add an explicitly invoked isolated reproduction runner. It has not been implemented. Existing assessment reads files and accepts externally produced rerun outputs. It never runs project commands.

Suggested first Codex task

> Inspect VERIFICATION.md, crateprep/readiness.py and the verification fixtures. Design an opt-in reproduction runner. Propose the isolation backend, threat model, offline dependencies, resource limits, read-only inputs, separate outputs and provenance schema. Specify absolute and relative numerical tolerances without changing existing exact checks. Describe failure behaviour when isolation is unavailable and a test plan using synthetic fixtures. Present the plan before implementing.

The original ChatGPT conversation is separate. This note captures the decisions needed to resume development.
