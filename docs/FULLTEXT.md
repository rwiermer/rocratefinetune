# Crate Studio 0.18 · Full-text findings

The four-way classifier now uses descriptions and article bodies. It is still a review aid. The larger gain on paper sentences did not carry over to the same extent on project documents. In the 52-passage pilot, the new classifier recovered two findings, lost one and flagged a computational warning as a finding. It missed 13 of 28 findings. Keep the binary model and human judgement in the workflow.

## Results

The positive class is a top prediction of finding. Each comparison uses identical cached inputs for the two heads. The pilot has provisional assistant labels. All other labels come from text rules. The scores cover classification of supplied passages only. Retrieval, document parsing and downstream crate quality require separate evaluation.

| Test set | Head | Precision | Recall | F1 | TP | FP | FN |
|---|---|---:|---:|---:|---:|---:|---:|
| Project pilot, 52 | 0.17 | 100.0% | 50.0% | 66.7% | 14 | 0 | 14 |
| Project pilot, 52 | 0.18 | 93.8% | 53.6% | 68.2% | 15 | 1 | 13 |
| Article sentences, 155 | 0.17 | 73.9% | 90.7% | 81.4% | 68 | 24 | 7 |
| Article sentences, 155 | 0.18 | 88.6% | 93.3% | 90.9% | 70 | 9 | 5 |
| DataCite descriptions, 113 | 0.17 | 97.1% | 91.9% | 94.4% | 34 | 1 | 3 |
| DataCite descriptions, 113 | 0.18 | 100.0% | 89.2% | 94.3% | 33 | 0 | 4 |

The 68 hard negatives are a subset of the 155 article sentences. Of these, 48 were method descriptions with numbers or outcome language and 20 were background passages with outcome language. The earlier head marked 21 as findings and the new head marked eight. All four roles are included in the article macro F1 of 0.842, up from 0.635. The article test has only five hypothesis examples. Sentences within an article are correlated, and the ten test papers are a small convenience sample. Rules used for both training and evaluation favour familiar wording. No claim of independent accuracy is justified. The original 75 masked passages remain untouched by fitting and scoring.

Open research/data/articles/Evidence-benchmark-0.18.html offline to filter the held-out sentences, check changed predictions and see the source of each excerpt. All test identifiers and predicted roles are in research/data/articles/predictions.jsonl. Pilot rationales are in research/results/science/labels.json. The two-label model is separate from both heads. Its earlier pilot finding F1 was 76.1%.

## Article corpus

Europe PMC searches targeted 2023 research articles across 12 topics. The collector requests the first 14 matches per search. This release froze a subset of successfully retrieved articles while other requests were pending. Search ranking, timeouts, filtering and the nine-paper cap per topic affect the sample. The DOI and XML hash manifest defines the release. Search labels indicate the retrieval query and can overlap.

| Split | Articles | Finding | Method | Background | Hypothesis | Total |
|---|---:|---:|---:|---:|---:|---:|
| Train | 49 | 366 | 231 | 93 | 6 | 696 |
| Development | 10 | 68 | 45 | 20 | 3 | 136 |
| Test | 10 | 75 | 50 | 25 | 5 | 155 |

The 987 short sentences include 284 from results, 281 from discussion or conclusion, 330 from methods and 92 from introductions. Combined results and discussion sections are counted under results. Each article belongs to one split. Papers with hypothesis examples are distributed first. Repeated DOIs, normalized titles and shared nine-word sequences are filtered. The older DataCite set is checked for shared DOIs and nine-word sequences. This cannot exclude different publications on the same research, related datasets or model pretraining overlap.

The source of each excerpt is keyed by PMCID in research/data/articles/sources.json, with author names, title, copyright where available, DOI, XML URL, digest and licence. Articles were selected by an explicit [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) link in the XML licence field. Source text was segmented into excerpts, XML markup flattened, whitespace and some citation numbers normalized, and role labels added. Retain the source manifest and attribution with redistributed excerpts. Section and paragraph indices are zero-based within body/sec and descendant paragraphs. The article licence applies to the source passages. The earlier metadata and Qwen components retain their own notices.

## Run locally

From the repository root, use the standard setup in README.md. For optional model scoring, run the following in a fresh Python environment.

~~~sh
python -m pip install ".[train]"
python -m tools.download large
crateprep assess examples/science --science-only --base big --adapter models/balanced
crateprep-web --base big --adapter models/balanced
~~~

Enable local inference on a new project import. Claims marks a disagreement when the binary finding preference crosses 0.5 in the opposite direction from the four-way decision. The JSON includes the classifier version and weight digest. Neither model removes candidates or changes the reproducibility score. The maximum is 24 scored candidate passages per project. Scores are uncalibrated. The example CLI output is research/data/articles/demo.json.

## Reproduce the comparison

Work on a copy. The full ZIP includes both feature caches and both classifier heads. Training replaces the 0.18 head. Use the same train extra or install CPU torch and safetensors for the cached comparison. The Qwen base is unnecessary for this step.

~~~sh
python -m research.training.train18
python -m research.reports.report18
python -m unittest -q
~~~

The 1,607 training rows combine 911 older descriptions with 696 article sentences. The 250 development rows combine 114 descriptions and 136 article sentences. Qwen2.5 1.5B stays frozen. The 64-unit head uses standardized mean and final token representations after eight layers, the same architecture as 0.17. Selection uses mean class-weighted development loss across the two sources, with each source weighted equally. Epoch 1 of 32 won. No benchmark-specific threshold was fitted. The model weights, training mix, random seed and development objective changed together. These results do not isolate the effect of any single change.

To verify the source snapshot and regenerate article vectors, use a dedicated XML cache and the pinned base. The first command downloads missing XML and refuses changed digests. The second runs inference locally.

~~~sh
python -m research.corpus.replay18 ../article-cache
python -m research.training.embed18 big
python -m research.training.train18
python -m research.reports.report18
~~~

For fresh discovery in a separate checkout, use research/corpus/collect18.py followed by python -m research.corpus.mine18 full18. A new search can change the corpus. Regenerate vectors before training. The old feature pipeline and review instructions are in EVIDENCE.md. Use research/corpus/review17.py with the current active head to score adjudicated forms only.
