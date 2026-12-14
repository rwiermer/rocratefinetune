# Project excerpts for RO-Crate metadata training

This increment adds 72 examples from 72 distinct files in 20 public GitHub repositories. Six repositories are new to the public corpus. Existing training projects can contribute additional files. The collection includes scientific libraries, tutorials, worked analyses, test code and data preparation scripts. A file is an example, not an independent research project.

## Coverage

| Source | Semantic | File access |
|---|---:|---:|
| Notebook Markdown | 41 | 0 |
| Notebook code | 0 | 3 |
| README | 4 | 0 |
| R script | 0 | 18 |
| Python script | 0 | 6 |

Semantic labels include 11 earth science, nine astronomy, nine health, two ecology, one economics and 13 unknown domains. There are 14 simulation and two survey labels. For 29 excerpts the method is unknown. Access examples contain 11 reads, nine writes and seven references without observed access in the excerpt.

## Selection and provenance

The examples were selected from previously downloaded public project archives by searching file types, topic terms and literal I/O calls. Each line in sources.jsonl contains a project, revision, URL, source SHA-256, one-based line or cell reference, evidence, derived prompt, label and path to the copied source notices. Notebook Markdown whitespace was collapsed. Source lines were trimmed and README lines joined. Notebook outputs and data files are excluded. The labels were assigned with AI assistance and code heuristics. They have no independent human review. A survey name can refer to an instrument or an observing programme. For example, the Sloan Digital Sky Survey excerpt has an astronomy domain and an unknown method.

The training objective is to predict only what the excerpt supports. A literal access is evidence of a possible operation, not evidence that the program ran successfully. Unknown means unsupported or outside the vocabulary. The benchmark excludes unknown reference fields when counting semantic accuracy. Training still teaches the model to emit unknown.

## Integrity and limitations

The verifier checked each selected file against its archive revision and digest and located the exact text. It never executed project code. To repeat with local GitHub ZIPs, use filenames OWNER__REPOSITORY.zip at the listed revisions and run python -m research.corpus.verify_sources ARCHIVE_DIRECTORY from the repository root. The full source archives are external.

The extension excludes validation owners, checks unique IDs and normalized prompts, and runs the existing reserved-project and cross-split audit. The original validation file is copied byte for byte. Similar topics, forks, upstream reuse and pretraining exposure remain possible. These examples overrepresent simulation and scientific software. They do not measure performance on new repositories. Review the upstream notices in extension/notices/ before reuse. No single license is asserted for all excerpts.
