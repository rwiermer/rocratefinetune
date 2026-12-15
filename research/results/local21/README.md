# Local CPU benchmark · Crate Studio 0.21

The fine-tuned 1.5B adapter returned 33 correct labels versus 19 for its untuned BF16 base. The gain came entirely from domain classification (22 versus 8). Both got 11 method labels right. Keep the adapter as a review aid. The sample is too small to select a deployment solely by model size.

## Paired results

All five Qwen2.5 Instruct configurations processed the same 48 public UCI title and abstract pairs. The 48 domain labels and 40 known methods give 88 scored fields. Eight unknown reference methods are excluded. A prediction of unknown on a known field counts as an abstention and earns no credit.

| Model | Correct / 88 | Incorrect | Abstained | Median seconds | p95 seconds | Peak RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.5B Q4_K_M | 5 | 57 | 26 | 0.55 | 0.78 | 629 |
| 1.5B Q4_K_M | 26 | 55 | 7 | 1.47 | 1.86 | 1,840 |
| 3B Q4_K_M | 27 | 14 | 47 | 2.98 | 3.85 | 3,477 |
| 1.5B untuned BF16 | 19 | 53 | 16 | 1.13 | 1.54 | 3,320 |
| 1.5B balanced BF16 | 33 | 16 | 39 | 1.14 | 1.42 | 3,323 |

The 1.5B GGUF run used less memory than the 1.5B BF16 base but made more incorrect assertions. The runtimes differ, so quantization alone cannot explain this result. The GGUF runs use the original instruction models without the balanced adapter.

## Evidence requirement

Prefer an existing deterministic rule. Otherwise accept the model only where eligible. Require a matching entry in the frozen evidence map for every suggestion. There is no confidence threshold in this comparison. The production selective policy is separate. A match indicates a supporting text span and does not guarantee scientific validity.

| Configuration | Correct | Incorrect | Abstained | Precision on proposed values |
| --- | ---: | ---: | ---: | ---: |
| Rules alone before evidence checks | 5 | 3 | 80 | 62.5% |
| 0.5B Q4_K_M with evidence | 8 | 4 | 76 | 66.7% |
| 1.5B Q4_K_M with evidence | 12 | 6 | 70 | 66.7% |
| 3B Q4_K_M with evidence | 16 | 6 | 66 | 72.7% |
| 1.5B untuned BF16 with evidence | 13 | 7 | 68 | 65.0% |
| 1.5B balanced BF16 with evidence | 22 | 5 | 61 | 81.5% |

The balanced model with evidence proposed 27 of 88 known fields. The 61 missing fields matter as much as the five incorrect suggestions when estimating reviewer workload. These are catalogue proxies on short descriptions. They do not measure complete RO-Crates, scientific claim accuracy or private data performance.

## Reproduction

From the checkout run `python -m research.reports.local21` for offline rescoring without weights. [The evaluator](../../evaluation/local21.py) verifies the UCI prompt hashes against the archived test set, sorts by hash and takes the first 48. Each prediction file records the two labels in domain, method order, keyed by prompt hash. Timings follow the same sorted order. The [scorer](../../reports/local21.py) checks matching subsets and label vocabularies. Do not mix runs with different counts.

For new measurements provision trusted weights locally. The GGUF names include size and quantization. The evaluator checks the pinned SHA-256 digests. The BF16 runs use the base hashes in [bases.json](../../../models/bases.json) and the [balanced adapter](../../../models/balanced/). Use a new directory outside the checkout for each experiment.

```sh
out=$(mktemp -d)
export HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 OPENBLAS_NUM_THREADS=1
for size in 0.5b 1.5b 3b
do
  python -m research.evaluation.local21 "$size" "gg/qwen2.5-${size}-instruct-q4_k_m.gguf" > "$out/$size.json" || exit 1
done
for arm in balanced base
do
  python -m research.evaluation.local21 "$arm" big > "$out/$arm.json" || exit 1
done
python -m research.reports.local21 "$out"
```

Measured on a shared Linux x86-64 CPU worker reporting AMD EPYC 9V74, Python 3.12.16, five inference threads, llama-cpp-python 0.3.16, CPU PyTorch 2.7.1, Transformers 4.52.4 and PEFT 0.15.2. One fresh process per configuration, batch size one, no explicit warm-up, one pass. Median and nearest-rank p95 include tokenization and both constrained label decisions. Setup including checksum verification is recorded separately. RSS is the Linux process high-water mark including mapped pages. Shared host load and file cache state can affect measurements.

These public timings used local files and offline model hub settings. For enforced runs set `CRATEPREP_OFFLINE=1` before invoking the evaluator on a [supported machine](../../../docs/OFFLINE.md). No cloud model was used. This single-prompt run differs from the earlier batched balanced archive on two of 96 outputs, both for uci-76. Retain the decoding and batching protocol when comparing runs.

## Expanded independent review

The [blank review form](blind.csv) combines the original 50 repositories and 12 distinct transfer repositories at pinned revisions. It is separate from the UCI timing benchmark. No independent reviewers have submitted labels yet. Give each reviewer only a copy of the form and [review instructions](REVIEW.md).

```sh
python -m research.corpus.review21 ../blank.csv
python -m research.corpus.review21 ../agreement.json --reviews ../first.csv ../second.csv
```

The reconciler rejects missing cases, altered identifiers or source details, invalid labels, missing rationales and overlapping reviewer IDs. Agreed known fields retain both rationales. Disagreements and shared unknowns stay separate. Do not treat agreement as independently verified until a maintainer checks the evidence and reviewer independence.
