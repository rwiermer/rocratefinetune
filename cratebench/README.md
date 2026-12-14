# Benchmark library

This package ships with the application. Its JSON files supply benchmark cases, references and held-out examples.

| Command or task | Implementation |
| --- | --- |
| `cratebench` | [Benchmark CLI](__main__.py) |
| `cratebench-public` | [Public projects](public.py) |
| `cratebench-holdout` | [Holdout evaluation](holdout.py) |
| `cratebench-semantic` | [Semantic labels](semantic.py) |
| `cratebench-relations` | [File relationships](relations.py) |
| `cratelearn` and model selection | [Learning utilities](learn.py) · [Training](training.py) · [Decision policies](selective.py) |

For the versioned experiments, source data and archived reports, see the [research workflow](../research/README.md).
