# Application map

The CLI and browser share the Python implementation. Start with the entry point for the action you want to change.

| Area | Files |
| --- | --- |
| CLI parsing and dispatch | [__main__.py](__main__.py) |
| Uploads, extraction queue, draft edits and downloads | [web.py](web.py) · `Studio` manages projects and `Handler` handles HTTP |
| Browser screens and interactions | [index.html](studio/index.html) · [app.js](studio/app.js) · [style.css](studio/style.css) |
| Demo project and recorded scores | [sample](studio/sample/) · [sample-model.json](studio/sample-model.json) |
| Inventory, extraction and review state | [core.py](core.py) · [documents.py](documents.py) · [relations.py](relations.py) |
| Metadata inference and grounding | [semantic.py](semantic.py) · [ground.py](ground.py) |
| RO-Crate generation and validation | [export.py](export.py) · [independent.py](independent.py) |
| Reproducibility assessment | [readiness.py](readiness.py) · [workflow_checks.py](workflow_checks.py) |
| Scientific claims, numerical checks and evidence | [science.py](science.py) · [claim_values.py](claim_values.py) · [trace.py](trace.py) · [evidence_adapter.py](evidence_adapter.py) |
| Opt-in reproduction | [reproduce.py](reproduce.py) · [isolation.py](isolation.py) · [runner limits](../docs/RUNNER.md) |

Keep the review record separate from the published crate. Only the explicit reproduction command may execute submitted workflows. See the [developer guide](../docs/HANDOFF.md) for testing.
