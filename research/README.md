# Research workflow

Run these modules from the repository root in a source checkout. The wheel contains the [application](../crateprep/) and [benchmark library](../cratebench/). The experiment scripts, corpora and archived runs stay in the repository.

| Stage | Code | Inputs and outputs |
| --- | --- | --- |
| Collect, verify and label | [corpus](corpus/) | [Data](data/), including [source notices](data/sources/notices/), [article manifest](data/articles/sources.json) and [review material](data/evidence/) |
| Prepare features and train | [training](training/) | [Adapters](../models/), [cached article features](data/articles/) and [packaged role classifier](../crateprep/roles.safetensors) |
| Score and compare | [evaluation](evaluation/) | [Workflow assessment](results/assessment/), [whole projects](results/whole/) and [science pilot](results/science/) |
| Rebuild reports | [reports](reports/) | [Results](results/) and [article report](data/articles/Evidence-benchmark-0.18.html) |

See the [local Qwen and ChatGPT pilot](results/cloud-pilot/) for paired metadata scores, limitations and the offline scoring script.

See the [local CPU measurements](results/local21/) and [62-project review instructions](results/local21/REVIEW.md) for the offline evaluation.

## Rebuild reports offline

These commands overwrite the corresponding reports in the checkout. Use a disposable checkout to compare them with archived results.

```sh
python -m research.reports.dashboard
python -m research.reports.whole_report
python -m research.reports.science_report
python -m research.reports.report18
python -m research.evaluation.benchmark15 ../archives research/results/assessment --report-only
```

## Reproduce an experiment

The numbered modules retain their original release numbers. For example, [train18](training/train18.py) trains the v0.18 classifier. Follow the [classifier instructions](../docs/FULLTEXT.md) for dependencies and the [benchmark guide](../docs/BENCHMARK.md) for archive verification. Keep blind review passages out of training.

[paths.py](paths.py) defines the checkout paths. Resolve relative source and notice references in archived corpus records from [data](data/). Leave recorded hashes and identifiers intact when moving files.
