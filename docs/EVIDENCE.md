# Historical evidence benchmark · 0.17

For the active classifier and current commands see [version 0.18](FULLTEXT.md). The previous head now lives at research/data/evidence/roles17.safetensors. The review script scores the current head.

**Use the role prediction as a second opinion.** The classifier missed half of the provisional findings in real project prose. For instance, the demo reports a difference of 1 °C. The binary model calls it a finding while the new classifier favours method. Both signals remain visible under Claims. No prediction changes the reproducibility score, confirms a result, or removes a candidate.

## How to run

Follow README.md for installation. The standard command works without model dependencies. Run these commands from the full release to enable both local predictions.

~~~sh
python -m pip install ".[train]"
python -m tools.download large
crateprep assess examples/science --science-only --base big --adapter models/balanced
crateprep-web --base big --adapter models/balanced
~~~

Select local inference for a new import. The bundled web sample uses recorded metadata. The CLI result with live inference is saved in research/data/evidence/demo.json. The 3 GB base is a separate download. The wheel contains the role weights. The full ZIP also includes the balanced metadata adapter.

## What was measured

| Provisional project pilot, 52 passages | TP | FP | FN | TN | Finding precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Existing binary prompt, threshold 0.5 | 27 | 16 | 1 | 8 | 62.8% | 96.4% | 76.1% |
| New four-way classifier, winning role is finding | 14 | 0 | 14 | 24 | 100% | 50.0% | 66.7% |

The eight repositories in the earlier pilot were held out of role training. The passages were inspected during prior development and provisionally labelled by an assistant. Both classifiers were evaluated directly on those passages, bypassing retrieval. The baseline uses archived scores. There is no independent validation of precision or generalization. See research/data/evidence/results.json.

| Weak labels from archived descriptions | Train | Development | Test | Test correct |
|---|---:|---:|---:|---:|
| Background | 429 | 53 | 53 | 52 |
| Finding | 299 | 37 | 37 | 34 |
| Hypothesis | 9 | 2 | 1 | 1 |
| Method | 174 | 22 | 22 | 21 |
| Total | 911 | 114 | 113 | 108 |

Test macro F1 was 0.969 against automated labels. Matching the same cue rules used to select passages can make this deceptively easy. One hypothesis example cannot characterize performance. The project pilot is a better warning about domain shift.

## Corpus and training

The 1,213 short passages come from archived DataCite API Abstract and Methods metadata. Each JSONL row includes a DOI, description index, query, search category, text hash, family and split. For source attribution, resolve each DOI via https://doi.org/ followed by the DOI. The 13 categories describe search terms. Discipline and language were not independently verified. Public metadata availability implies no rights to the underlying project files.

research/corpus/mine17.py selects one exclusive cue class per excerpt, groups connected DOI records and matching normalized titles, takes one example per family and rejects shared nine-word sequences. This reduces duplication without guaranteeing independence between underlying studies. Earlier metadata tasks could use titles from the same records. The 75 reserved excerpts are cue-stratified with their role labels removed. They were excluded from feature extraction, training and scoring. No independent reviews have been collected.

The classifier pools mean and final normalized token representations after eight frozen Qwen2.5 1.5B Instruct layers. A train-only standardized 3,072-dimensional input feeds a 64-unit GELU hidden layer with dropout and four outputs. The balanced metadata LoRA acts later in the network. Class-weighted development loss selected epoch 2 of 40. Only the new classification head was trained. Preferences are uncalibrated.

## Reproduce

Work on a copy. Training overwrites the head and results. The cached vectors cover the 1,138 labelled rows and 52 pilot passages. Use the train extra above or install torch and safetensors to retrain from cache.

~~~sh
python -m research.training.train17 research/data/evidence/vectors.safetensors
python -m research.corpus.structured17
python -m unittest -q
~~~

To regenerate vectors, run the following with the pinned base and a directory for project archives. Add --offline for a populated cache. The script checks tree and passage digests. Source archives and raw search snapshots are excluded. Mining from an existing snapshot directory uses python -m research.corpus.mine17 SNAPSHOTS output.jsonl. Live search can yield different records.

~~~sh
python -m research.training.evidence_features big ../archives regenerated.safetensors
python -m research.training.train17 regenerated.safetensors
~~~

## Structured checks

Four other tasks use deterministic code. The 128 controlled examples in research/data/evidence/controlled.jsonl exercise known patterns. All passed. These cases are regression tests and provide no estimate of real-world accuracy.

- 32 quantity cases cover signs, decimals and scientific notation. Offsets are zero-based, end-exclusive within the quoted passage. Recognized units are local. Unknown units, dates and identifiers may be missed or misread.
- 48 artifact cases check unique numbered file stems and abstention on missing or ambiguous candidates. A suggestion never marks a file attached.
- Eight method cases check four existing prompts about randomization, filtering, splitting and imputation. Adjacent paragraphs may answer the question.
- 40 assertion cases compare single scalar values in direct Python equality checks on a shared output. A unit in the passage requires a matching unit comment such as # unit=kg. Supports and contradicts refer only to agreement with the expected literal. Different paths are unrelated and filtered before display. Unsupported comparisons yield insufficient evidence. No project code runs. Inspect variable identity, units, uncertainty and actual results manually.

## Independent evaluation

Give two reviewers separate copies of research/data/evidence/blind-review.csv and research/data/evidence/REVIEW.md. Use the comparison command to locate disagreements, then adjudicate and score a completed copy. The script validates IDs, roles and reasons. Reviewer independence must be established separately. Uncertain final labels are counted and excluded. Retain the coverage count alongside any score.

~~~sh
python -m research.corpus.review17 --compare first.csv second.csv
python -m research.corpus.review17 --score final.csv big
~~~
