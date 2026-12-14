# Developer guide

## Start here

Use Python 3.11 or newer. On macOS or Linux, from the repository root run

~~~sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m unittest -q
crateprep assess examples/science --science-only
crateprep-web
~~~

The desktop browser application runs locally. Optional Qwen model downloads and training dependencies are described in [the root README](../README.md). Adapter weights and cached features are included. The large base models are separate downloads.

## Working map

| Area | Entry points |
|---|---|
| CLI, extraction and export | crateprep/__main__.py, core.py, export.py |
| Web review and human edits | crateprep/web.py, crateprep/studio/ |
| Provenance and reproducibility | crateprep/readiness.py, workflow_checks.py, trace.py, claim_values.py, VERIFICATION.md |
| Scientific claims and classifier | crateprep/science.py, evidence_adapter.py, FULLTEXT.md |
| Training and evaluation | cratebench/, research/training/train18.py, research/data/articles/, research/data/evidence/, BENCHMARK.md |
| Two-step synthetic example | examples/verification/crate and examples/verification/rerun |

The 0.18 classifier remains active in 0.19. Labels are provisional. The project pilot found 15 of 28 findings. Keep model disagreements visible. The 75 reserved passages still require independent human review.

## Version 0.20

Read RUNNER.md before changing the opt-in CLI runner. Planning, extraction, browser review and assessment remain read-only with respect to the submitted project. Actual execution is limited to declared Python steps in a Linux sandbox. No model is needed. The ordinary test suite skips the live sandbox tests. Use CRATEPREP_TEST_SANDBOX=1 on a suitable disposable worker to include them.

Current implementation lives in crateprep/reproduce.py and crateprep/isolation.py. The main open questions are support for pinned offline dependencies, portability and validation against a wider range of real workflows.
