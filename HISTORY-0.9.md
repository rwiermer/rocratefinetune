# RO-Crate tooling and local metadata experiments • 0.9.0

Start with report.html for offline inspection. The CLI works with rules alone. A local adapter can suggest controlled labels, and a reviewer approves the metadata before export. Treat the expanded adapter as experimental.

## What changed

We trained two Qwen2.5 1.5B Instruct adapters with one matched recipe. Control uses 672 training examples. Expanded uses 3,285. Both use the same 154 validation records and 254 external cases or probes. The third directory, baseline, preserves the earlier 0.8 one-epoch adapter with a different loss. Use control to isolate the change in training corpus under the fixed epoch budget. Expanded also receives more optimizer steps.

| Measure | Control | Expanded |
|---|---:|---:|
| Model domain correct on UCI, 188 known | 61 | 80 |
| Model domain wrong / missing | 48 / 79 | 57 / 51 |
| Previously represented domains, 62 known | 56 | 31 |
| Other domains, 126 known | 5 | 49 |
| Model method correct / wrong on UCI, 143 known | 2 / 1 | 32 / 2 |
| Selective UCI domain correct / wrong / missing | 61 / 54 / 73 | 49 / 32 / 107 |
| Grounded UCI domain correct / wrong / missing | 46 / 26 / 116 | 34 / 20 / 134 |
| Grounded UCI method correct / wrong | 9 / 1 | 8 / 1 |
| Grounded R domain correct / wrong, 21 known | 13 / 0 | 11 / 0 |
| Model false accesses on 12 hard negatives | 11 | 3 |
| Grounded false accesses / missed real accesses across 24 probes | 0 / 0 | 0 / 2 |

The raw model learns more domains but loses ground in health and earth science combined. Grounded UCI domain precision is 63.9% for control and 63.0% for expanded. More examples have yet to improve the end-to-end result. The earlier baseline's selective stage got 62 UCI domains right and 64 wrong. On R it went from 20 correct selective to 13 correct after grounding including negation checks. Seven correct answers lost support. See scores.csv for every stage, domain-slices.csv for original versus new labels, and decisions.csv for prompt hashes, source references and outcomes.

Rules have priority. Hybrid adds eligible predictions. Selective applies per-field thresholds fitted to maximize validation coverage with at least 10 positive claims and at least 90% observed precision. Expanded cleared this for domain only (30/33). Method and access fall back to rules. There were zero eligible negative access cases in calibration. The 12 original challenges were solved by rules alone. Stress probes are paired and previously examined. The evidence vocabulary was developed after earlier evaluations. These are regression checks. Precision excludes abstentions, correct negatives and fields without a reference. UCI areas and single supported tasks are proxies, particularly weak for research methods. The 30 R projects have just six known methods. No independent human adjudication was performed.

Grounded requires matching source evidence. Semantic matches include excerpt offsets and exclude some nearby negations. File suggestions require a compatible operation and target argument, with limited adjacent variable resolution. Inspect cited lines, cell references and hashes before approval. A keyword can be incidental. Static snippets can miss multiline operations or mistake quoted code or dead code for activity. No upstream project was executed. Local validation checks the implemented constraints only.

## Install and try

Use Python 3.11+ in a fresh environment from the extracted directory. The license and date here apply only to the fictional demo.

```sh
python -m pip install --no-index dist/*.whl
crateprep scan examples/stations --state ../demo-state
crateprep enrich --state ../demo-state
crateprep inspect --state ../demo-state
crateprep review --state ../demo-state --set license=CC0-1.0 --set datePublished=2026-01-01 --approve
crateprep build --state ../demo-state --output ../demo-crate
crateprep validate ../demo-crate
```

For optional CPU inference, download the pinned base separately and run on a fresh state. Policies load from each adapter directory. Inspect model_decisions for raw and withheld predictions.

```sh
python -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu
python -m pip install transformers==4.52.4 peft==0.15.2 accelerate==1.7.0
python download.py large
crateprep scan examples/stations --state ../local-state
crateprep enrich --state ../local-state --base big --adapter expanded --cpu
crateprep inspect --state ../local-state
```

## Corpus and replay

The 2,945 semantic examples and 340 access examples combine previous/ with two additions. The validation split remains byte-identical. sources/metadata.jsonl contains 2,456 DataCite titles with weak topic and method labels covering 13 domains and nine methods. Filtering checks DOI aliases, related records, validation queries, normalized titles and high word-set overlap with prior and UCI records. Shared subjects, publication families and pretraining overlap remain possible.

sources/projects.csv pins code, data, result and documentation files in nine public compendia. The 157 access windows in sources/compendia.jsonl include 72 direct cases, 11 paired read/write cases, four mentions and 70 constructed sibling-file contrasts. Of the negative examples, 48 pass model eligibility. Negative means no supported operation on the candidate within the window. Examples from the same project are correlated. See sources/notices, extension, notices, review/attribution.csv and the Qwen license. Upstream terms vary. Full archives and base weights are external.

Offline verification and report regeneration require no model. Use a fresh output directory.

```sh
sha256sum --quiet -c SHA256SUMS
python -m unittest -q
cratelearn audit dataset
python assemble.py ../rebuilt
diff -r dataset ../rebuilt
python dashboard.py
```

For a source refresh in a disposable copy, run python fetch_projects.py then python compendia.py. The downloader verifies all 36 pinned files. Use python fetch.py then python metadata.py for a new DataCite search. Live results may change. Use the supplied JSONL files for exact replay.

## Training experiment

LoRA targets the last MLP down projection only, with rank 16, alpha 32, dropout 0.05 and 167,936 trainable parameters. Frozen BF16 features cache the projection inputs and pre-normalization residual at each constrained choice. Training adds the differentiable delta and computes cross entropy over allowed first tokens. Method training uses the reference domain prefix. Evaluation reloads the full model and conditions on the predicted domain. AdamW uses 0.0005, batch 32, seed 42, three epochs. The original run reused verified earlier frozen activations for previous/. Recomputing from scratch may introduce numerical variation.

Expanded validation loss rose from 0.534 at epoch two to 0.859 at epoch three while training loss fell. Both runs use the scheduled final epoch. This is a single seed. Next test early stopping with a separate development split, more genuine access negatives for calibration, and independent project-level labels before promotion.

Run in a fresh copy after installing the CPU dependencies and downloading the base. The holdout command needs network access to populate snapshots. Derived feature caches consume additional disk space.

```sh
cratebench-holdout --cache snapshots --out ../rules
mkdir shipped
mv control expanded shipped/
for part in previous metadata compendia; do python features.py "$part"; done
for arm in control expanded; do
  python train.py "$arm"
  python measure.py "$arm"
  python check_model.py "$arm"
done
python reference.py
python dashboard.py
```

The scorer checks case alignment and validation-derived policies. check_model.py spot-checks two prompts per task against full constrained generation. For offline replay of the published metrics keep the shipped adapters, logs and grounding.json together.
