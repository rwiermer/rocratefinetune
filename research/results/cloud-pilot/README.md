# Local Qwen versus ChatGPT · metadata pilot

The balanced Qwen2.5 1.5B Instruct adapter matched 178 of 394 known labels (45.2%). A cloud ChatGPT session matched 272 (69.0%). With identical rule precedence and citation requirements, the difference fell to 17 labels (4.3 percentage points). These numbers measure three classification tasks. They do not measure complete RO-Crates, scientific claim extraction or successful reproduction.

## Exact matches

| Source and task | Known labels | Rules | Local | ChatGPT | Local with evidence | ChatGPT with evidence |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| UCI domain | 188 | 10 | 92 | 135 | 54 | 65 |
| UCI method | 143 | 8 | 37 | 76 | 23 | 27 |
| R repository domain | 21 | 7 | 17 | 19 | 12 | 13 |
| R repository method | 6 | 0 | 4 | 6 | 2 | 3 |
| File access challenge | 12 | 12 | 12 | 12 | 12 | 12 |
| File access stress probes | 24 | 22 | 16 | 24 | 24 | 24 |
| **Total** | **394** | **59** | **178** | **272** | **127** | **144** |

Of the 394 scored decisions, 96 were correct only for ChatGPT and two only for Qwen. The other 296 were ties on correctness. Fields from one project are correlated. The pooled result gives each known label equal weight.

## What a reviewer would see

For the 358 known domain and method labels, the raw local model proposed 219 values (150 correct, 69 wrong) and abstained 139 times. ChatGPT proposed 306 (236 correct, 70 wrong) and abstained 52 times. In particular, incorrect methods rose from 10 to 16. Of the 143 scored UCI methods, 115 are classification. Always predicting classification would match 115, exceeding both models on that slice while ignoring whether the text supports it.

After evidence filtering, local suggestions included 91 correct and 27 incorrect values (77.1% precision). Cloud suggestions included 108 correct and 30 incorrect values (78.3% precision). Of the 17 extra matches, 15 came from UCI. On the R repositories, only 27 of 60 fields had known references. There is too little evidence here to justify replacing local review with cloud processing.

The evidence comparison uses the [existing scorer](../../evaluation/score.py) rule priority, eligibility and nonempty citation checks with [frozen evidence](../../data/grounding.json). It omits confidence thresholds for both models because the session supplied no comparable probabilities. It is an experiment, separate from the deployed selective policy. A citation match does not establish correctness.

## Protocol and limitations

- The [balanced test file](../../../models/balanced/test.json) covers 188 UCI descriptions, 30 archived R projects and 36 file-access snippets. All 254 reconstructed prompt hashes matched the archive. Predictions are paired by hash and field. Unknown reference labels (78 of 472) are excluded. An unknown prediction on a known reference counts as a miss. For access, none is a valid class.
- A fresh CPU run with the v0.12 evaluation code and pinned base and adapter reproduced all 472 archived Qwen predictions. The run manifest, test file and grounding data matched the corresponding Git blobs at commit 84fcf4b.
- The cloud comparator was the ChatGPT coding session conducting this pilot. It classified numbered batches in prompt-hash order using the existing label vocabularies and instructions, with whitespace normalized. R documentation was viewed in sections, some with abbreviated variable descriptions. Answers were encoded as short labels and expanded into [cloud.json](cloud.json) before scoring. The session saw benchmark code including probe construction, but the labeling views omitted reference fields and saved local answers. This was a single contextual run without an independently pinned API model, isolated per-case conversations, token accounting or repeat trials.
- UCI area and task tags are proxies. A description can establish how data were collected without stating a downstream learning task. The [historical evaluation](../../../docs/history/HISTORY-0.10.md) also describes prior exposure to these suites. Public examples may appear in pretraining. Treat this as a pilot for selecting a follow-up benchmark.
- For a stronger comparison, freeze a new sample of real repositories, obtain independent evidence-backed annotations and run a named model snapshot on one complete prompt per request. Measure reviewer corrections, unsupported suggestions, latency and cost alongside coverage.

## Recheck the scores

From the repository root run `python research/results/cloud-pilot/rescore.py` with Python 3.11 or newer. The script checks the three input digests, requires complete pairing and prints per-suite counts. It replays scoring only. No weights, credentials or network access are required.
