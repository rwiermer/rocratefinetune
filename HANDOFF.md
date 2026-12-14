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

## Version 0.20

Read RUNNER.md before changing the opt-in CLI runner. Planning, extraction, browser review and assessment remain read-only with respect to the submitted project. Actual execution is limited to declared Python steps in a Linux sandbox. No model is needed. The ordinary test suite skips the live sandbox tests. Use CRATEPREP_TEST_SANDBOX=1 on a suitable disposable worker to include them.

Current implementation lives in crateprep/reproduce.py and crateprep/isolation.py. The main open questions are support for pinned offline dependencies, portability and validation against a wider range of real workflows.
