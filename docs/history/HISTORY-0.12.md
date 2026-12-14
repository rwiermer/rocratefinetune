# RO-Crate Finetune 0.12.0

Open **whole/report.html** for the 50-project dashboard. Expand a repository to inspect evidence and author identifiers. **recorded-crate/** is a worked example with a real, recorded execution on fictional data. This iteration changes deterministic extraction and validation. It reuses the 0.10 balanced adapter and frozen 0.11 model decisions. No model was retrained.

## Results and limitations

All 50 attached test crates passed local checks and roc-validator 0.14.0 using ro-crate-1.2 at REQUIRED severity. Each external run reported 70 executed checks and three skips. The validator ran offline with a populated HTTP cache. The test did not cover all recommended or optional checks, legal accuracy, identity verification or the truth of scientific claims.

| Evidence | Observed |
|---|---:|
| Repositories / payload files | 50 / 9,607 |
| Projects with software creator metadata | 40 |
| Unique checksum-valid software ORCIDs | 55 |
| First author matches on R reference subset | 30/30 |
| First ORCID matches on R reference subset | 10/10 |
| Projects with declared software licenses | 40 |
| Data files with license links to declarations | 4 across 2 projects |
| Recognized notice files | 10 |
| DOI records resolved | 24/25 across 12 projects with matches |
| Crossref / DataCite | 13 / 11 |
| Workflow targets / projects | 33 / 4 |
| Completed runs from supported logs in the benchmark | 0 |

One DOI, 10.5281/zenodo.5140009, did not resolve during collection. Its status is recorded as missing. Reference checks use existing labels derived from package declarations. They do not authenticate authors or measure the correctness of every extracted name. ORCID checks verify format and check digits. No live ORCID service is used.

The 50 projects comprise 30 R packages, 10 previously studied public projects and 10 research repositories. Default scans filled 63 of 200 required root fields. With package identity enabled for the R group, coverage stayed at 98 of 200, including 50 names and 48 descriptions. No inferred software license or paper date was silently applied to the dataset. The benchmark simulates approval and uses temporary test values for missing fields to exercise export. All 50 required such values. Test overrides are excluded from coverage. The temporary payload copies were discarded.

Static discovery identified 118 script/file pairs and matched 27 of 29 direction references. The 33 workflow targets are declarations, not proof of execution. A generic model log, a Makefile or a successful build of the crate cannot establish a scientific run. The separate stations example is excluded from all benchmark counts.

## Installation and example

Use Python 3.11+ in a fresh virtual environment. The wheel requires PyYAML. The validator is optional.

```sh
python -m pip install dist/*.whl roc-validator==0.14.0
crateprep scan examples/recorded --state ../state12
crateprep enrich --research --state ../state12
crateprep inspect --state ../state12
crateprep review --state ../state12 --accept 1,2,3,4,5,6,7 --set license=CC0-1.0 --set datePublished=2026-12-14 --approve
crateprep build --state ../state12 --output ../example12
crateprep validate ../example12
crateprep validate ../example12 --independent --online
crateprep validate ../example12 --independent
```

The example license, date and selection IDs are specific to the included fictional project. On real projects inspect proposals first, including ambiguous references, file inclusion and rights. Use **--package-root** on scan only when the package is the research object. **--accept** selects proposal IDs, **--set** resolves dataset fields, and **--approve** authorizes export. Changing accepted proposals invalidates prior approval.

Independent validation needs the validator's HTTP resources cached locally. Use the online option on the included example to warm that cache. The normal independent command is offline. The validator may fetch remote resources in online mode. The local validator remains available without roc-validator.

## Sources and scope

* CITATION.cff, R DESCRIPTION and pyproject.toml supply author and software candidates. R Author fields and a limited literal Authors@R syntax are supported. R expressions are never executed. Explicit dataset CFF authors may be accepted on the root. Software credits, preferred citations and registry works are linked separately. Complete software records with a URL and version use SoftwareApplication. Less complete records use CreativeWork with software genre.
* Data Package licenses apply to listed inventory resources. Individual resource declarations take precedence. Ambiguous multiple-license lists are withheld. LICENSE text recognition annotates the notice file only. It cannot determine dataset rights. Verify the actual terms before distribution.
* Research mode detects DOI candidates in root README and citation sources. Up to 12 distinct identifiers are considered per project. **--resolve-dois** is required for network lookups. It sends DOI strings to the DataCite or Crossref public REST endpoints, never project files. Responses are cached by default under the state directory. Use **--doi-cache DIRECTORY** to choose a cache or **--doi-cache whole/registry.json** for the frozen offline records. Review public identifier disclosure before enabling lookup. A README mention becomes a related work and does not establish a project DOI. Registry titles and author information are attributed through the DOI, provider, source location and response hash. The archive includes normalized records only.
* A conservative reader recognizes literal Makefile targets, selected Snakemake, Nextflow and WDL definitions, Nextflow trace.txt or trace.tsv rows and the documented workflow-run.json example. Trace entries require COMPLETED and zero exit status. Missing output links remain unknown. The custom JSON format requires a completed status, zero exit code, ordered timezone-aware times and resolvable local file paths. Accepted actions are exported as CreateAction records linked to their log. Logs are evidence supplied by the project, not verified historical facts.
* **example_run.py** explicitly runs only the bundled station analysis and updates its example log. Normal scanning never executes project code. To preserve the archived hashes, rerun the example in a disposable copy. The recorded execution used the shipped input and analysis.py. Author Jane Example is fictional.

For optional local inference see HISTORY-0.10.md. The previous retrieval, model comparison and evidence budget are described in HISTORY-0.11.md. The top-level report.html is the legacy 0.10 comparison. Use the commands below for this release.

## Reproduce

```sh
sha256sum --quiet -c SHA256SUMS
python -m unittest -q
python whole_report.py
```

For a complete rebuild, use a disposable copy, the validator dependency, a populated validator cache and a new result directory. This downloads pinned GitHub archives unless --offline is added. Neither base model is required for the frozen prediction replay.

```sh
python benchmark12.py ../archives whole/registry.json ../runs12 --jobs 3
python whole_report.py ../runs12
```

The runner checks repository revisions and tree hashes, replays the balanced model only on matching prompts, builds attached crates and validates the full selected payload. The reporting step recomputes whole/context-scores.csv, crate-scores.csv, edge-scores.csv, model-scores.csv and report.html. Use --resume only with unchanged inputs after an interruption. Raw run directories include extracted snippets. Keep them private for non-public material. Statistics for individual reviewers can be generated with whole_review.py and the existing blinded forms. The project-level semantic labels remain provisional.
