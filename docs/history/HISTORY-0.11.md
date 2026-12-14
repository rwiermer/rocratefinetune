# RO-Crate Finetune 0.11.0

Open **whole/report.html** for the current 50-project study. Expand a repository to follow links to its source revision, inspect proposed file operations and compare the models. The top-level report.html is the previous frozen 0.10 regression study. This release reuses its balanced adapter. No new training was done.

## Install and try

Use Python 3.11+ in a fresh environment from the extracted directory. The wheel includes the CLI and its deterministic parsers. Model dependencies are optional.

```sh
sha256sum --quiet -c SHA256SUMS
python -m pip install --no-index dist/*.whl
python -m unittest -q
python whole_report.py
crateprep validate demo-crate
crateprep scan examples/stations --state ../demo-state
crateprep enrich --research --state ../demo-state
crateprep inspect --state ../demo-state
crateprep review --state ../demo-state --accept 1,2 --set license=CC0-1.0 --set datePublished=2026-01-01 --approve
crateprep build --state ../demo-state --output ../stations-crate
crateprep validate ../stations-crate
```

The example is fictional. Its two approved links connect analysis.py with the input CSV and generated means. Check IDs and metadata separately on real projects. When the package itself is the research object, use **crateprep scan DIRECTORY --package-root --state STATE** to use the root R DESCRIPTION for the name and description. This overrides conflicting README identity suggestions while retaining the evidence. It leaves dataset rights and dates for review.

Use **crateprep enrich --research --state STATE --base big --adapter balanced --cpu** before selection for local model suggestions. HISTORY-0.10.md describes installing the pinned CPU stack and downloading the 1.5B base. Both model bases and the public source archives are external.

## Ingestion and evidence

Research mode selects up to six short, deduplicated excerpts from documentation, manifests, publication sources, notebooks and scripts. It examines up to 60 files per category, with a 4 MiB limit per file and up to 100 candidate lines per file. Locations are one-based, including notebook cell numbers. A stored SHA-256 binds each excerpt to the scan. Publication sources include R Markdown, Quarto, TeX, BibTeX, Rd and selected plain-text abstracts. PDF and Word content are outside this reader. The benchmark logged 2,815 skipped retrieval candidates due to bounds or unreadable content. The limits apply to semantic retrieval separately from packaging and static analysis.

Static discovery examines up to 5,000 R, Python, notebook, R Markdown and Quarto sources. It resolves compatible file arguments against the inventory, rejects ambiguous paths and reports input and output groups per script. Inspect directions and citations in the enrichment response. Accepted links export as mentions. Static calls do not establish that a workflow ran or that every output depends on every input. Some dynamically constructed paths, multiline expressions and external data are missed. Untrusted project code is never executed by the scanner. Inspect source content and the payload before approving a real crate.

## What was measured

The benchmark covers 10 previously studied public datasets or software projects, 30 CRAN repositories and 10 research repositories. All are pinned by commit and tree digest in whole/projects.json. The mix favors R and includes repositories lacking deposited inputs or rendered results. No exact repository ID matched the supervised splits. This check cannot exclude forks, upstream reuse, prior evaluation exposure or pretraining overlap.

* The 50 temporary crates contained 9,607 selected files. The local validator checked the descriptor, root fields, file graph, references, sizes and checksums. The runner also checked static links and replayed keywords against the exported graph. This is a local subset check, not independent conformance certification.
* Four required root fields were counted per project before test overrides. Default scans proposed 63 of 200 fields. Using package identity for the 30 R repositories raised this to 98, covering 50 names and 48 descriptions. None supplied an automatically accepted dataset license or publication date. All 50 builds used test-only values for missing fields and simulated approval, then discarded the temporary crates. No test value counts toward coverage.
* All 40 names with references and all 10 referenced descriptions matched normalized values or hashes. The 30 R package names are a declaration consistency check. Default scans alone matched eight R names, differed on four and omitted 18. The other root fields lack independent reference coverage.
* Static discovery inspected 2,356 sources and identified 118 script/file pairs in 16 projects. Of those, 66 were read-only, 39 write-only and 13 both. Eighteen scripts across five projects had both input and output candidates. On 29 previously labeled pairs, 27 matched the reference direction exactly. Two version-dependent output paths were missed in the carbon budget generator. The other discovered pairs have no exhaustive reference set.

## Reproduction

The archived CSVs and HTML can be rebuilt offline with python whole_report.py. The replay logs omit project text. For live reconstruction use new output directories in a disposable release copy. Downloads use pinned archives and model digests. Check the upstream model terms before downloading. The GGUF inference script uses llama-cpp-python 0.3.38 and its low-level logits interface.

```sh
python crates.py ../archives ../packets
python compare_models.py ../packets balanced big
python -m pip install llama-cpp-python==0.3.38 --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
python fetch_3b.py ../qwen3b.gguf
python compare_models.py ../packets 3b ../qwen3b.gguf
python crates.py ../archives ../with-model --offline --replay
python whole_report.py ../with-model
```

To rebuild with the supplied predictions, run only the last two commands with a populated archive cache or remove --offline to fetch the archives. The benchmark rejects stale prompt hashes. Numerical changes in inference can affect close decisions.

For independent review distribute only whole/blind.csv and whole/REVIEW.md to two reviewers. Then use python whole_review.py first.csv second.csv agreement.json. No independent human labels were collected for this release.

## Model comparison design

The same bounded packet and controlled vocabulary feed both models. Each picks a domain from the allowed first-token logits, receives the rest of that label and separator, then picks a method. Prompt hashes must agree across the two logs. The tuned model uses Qwen2.5 1.5B Instruct with the balanced LoRA adapter in BF16. The larger model is the unmodified [Qwen2.5 3B Instruct GGUF](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/tree/7dabda4d13d513e3e842b20f0d435c732f172cbe) Q4_K_M. Quantization, model size, runtime and training differ. The comparison cannot isolate a parameter-count effect.

The primary results use a separate prompt evaluation per repository. During verification a shared-prefix run changed some raw decisions. Both arms were rerun without cross-project cache reuse. Five raw 1.5B labels changed, with identical deployed choices. The report uses the fresh runs only.

Only 18 domains and 14 methods have provisional project-level reference labels. The R dataset documentation labels from the earlier study describe individual datasets and were deliberately withheld here. Unknown references are excluded from precision and counted separately when the model makes a claim. Corroborated results give deterministic rules priority and require a matching source phrase. The deployed tuned model adds its original confidence thresholds. No equivalent calibration is available for the larger model.

Nine of 100 raw 3B choices differed between the preliminary and fresh configurations. Three fresh-context spot checks reproduced the final labels. The tuned model got 10/18 domains and 4/14 methods right before filtering, compared with 2/18 and 2/14 for 3B. After the deployed confidence and evidence checks, the tuned pipeline got six domains and six methods right versus six and five with rules alone. Eight deployed claims had no reference. This small, incompletely labeled sample gives little evidence of a benefit from model-only scaling.
