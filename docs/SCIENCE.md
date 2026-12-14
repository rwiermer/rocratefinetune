# Crate Studio 0.19 · Scientific evidence review

See [claim verification](VERIFICATION.md) for per-claim traces, numerical checks and rerun comparisons.

## Workflow

Use a fresh extraction in the web app. Each Claims card retains an original passage and source location. Choose Finding, Other (Exclude), Needs evidence or Pending. Select an optional supporting path from the inventory. Enter reasoning and save the draft. The review file has separate machine suggestions and human decisions, keyed by source location and passage digest. A new review does not change the original text. Unapproved review downloads are working copies, and paths are validated when saving. The approved assessment and audit include the decisions. These private annotations are kept outside the published crate. Review files can contain quoted text from private projects.

In the full release, try the attached fictional examples/science. The model outputs for that example are in research/results/science/demo-live.json. Run the following in a Python environment set up per README.md.

~~~sh
crateprep-web
crateprep assess examples/science --science-only
crateprep assess examples/science > assessment.json
~~~

For projects with local text PDFs, install the pdf extra and explicitly enable parsing. No external publication is downloaded. Use only trusted files. PDF text order and line breaks may be unreliable. Scans require prior OCR.

~~~sh
python -m pip install ".[pdf]"
crateprep-web --pdf
crateprep assess YOUR_CRATE --pdf --science-only
~~~

For optional CPU inference install the train dependencies, obtain the pinned base as described in README.md, then use either command.

~~~sh
crateprep-web --base big --adapter models/balanced
crateprep assess YOUR_CRATE --science-only --base big --adapter models/balanced
~~~

The existing Qwen2.5 1.5B adapter was trained for earlier metadata tasks. The original pilot uses a constrained two-label prompt without additional training. Preference is normalized over the two answer tokens only. Results are not calibrated and cannot establish scientific truth. No prediction silently accepts or excludes a passage. The automatic readiness counts and CI gates remain separate.

## Evidence interpretation

- Text is taken from individual source lines in Markdown, R Markdown, Quarto, LaTeX, reStructuredText, AsciiDoc, selected text documents and optional text PDFs. Candidate signals include result wording, references, numerical file mentions and selected Markdown section headings. This is English-oriented. Multiline statements and inline code can be misread.
- An attached path is in the inventory. Missing means that no attached path matched a literal reference. A definition means an anchor was found but its file could not be resolved. Ambiguous and unresolved references require inspection. A file generated during rendering can legitimately be missing before execution.
- Figure and table tracing recognizes selected local Markdown, Quarto, LaTeX and R Markdown conventions. R chunks are searched up to 50 lines and TeX labels use a bounded lookback. No dynamic expressions are evaluated. A table source CSV is evidence of an input to rendering.
- Linked Python comparisons refer to the same resolved output through a supported read or variable assignment. Shared number strings can help locate an expected value. Check units, groups, uncertainty and tolerances manually. The engine cannot judge whether an assertion actually tests the intended scientific proposition.
- Method questions flag incomplete cues in individual lines about randomization, exclusion decisions, train/test splitting or missing values. Check the surrounding document. They are prompts for clarification, not confirmed defects.
- Caps include 48 prioritized documents, 256 KiB per text file, 25 pages per PDF under 10 MB, 60 Python test files, 200 candidate passages and 32 method prompts. Up to 24 passages, prioritized by wording, can be scored per extraction. The binary model sees up to 240 passage tokens. The new [role adapter](FULLTEXT.md) uses up to 96. No project code or tests are executed.

## Pilot audit

The selected set comprises 52 real passages from eight pinned repositories. Provisional labels and rationales were assigned by the assistant after reading source excerpts. A finding is a substantive observed result, comparison or conclusion attributed to the study. A plan, question, implementation detail, setup or background statement alone is Other. These labels are not independent human adjudications.

The first-pass detector surfaced 18 of 28 provisional findings. Adding Results, Findings and Conclusions section cues raised retrieval to 24/28 with nine other passages. This was development on the same small sample. The live model was run on all 52 passages separately from retrieval. Its two-label decision favored finding on 27 of 28 findings and 16 of 24 other passages. Intersecting both decisions would give 23 correct and six incorrect positives. The live interface deliberately retains every candidate. The subset calculation uses the saved model scores on the selected passages and does not simulate per-project budget limits.

The reference audit checked 16 selected, non-synthetic links in three repositories against source definitions and pinned file trees. Eight were attached and eight absent. All 16 target paths and availability states matched. This is a narrow development check. No validated performance estimate exists for detecting undocumented methodological choices or the scientific adequacy of tests.

## Reproduce and adjudicate

Open research/results/science/report.html offline. Source links open the corresponding pinned repositories online. To regenerate the pilot use an archive cache indexed by commit. Missing source archives are fetched from GitHub by the first command. Tree and passage hashes are checked. The source archives and Qwen base are excluded from the release.

~~~sh
python -m research.evaluation.benchmark16 ../archives ../pilot16
python -m research.evaluation.benchmark16 ../archives ../live16 --offline --base big
~~~

For an independent review distribute only research/results/science/blind-review.csv and the definition of a finding above. Reviewers should inspect each source line in context without seeing the detector outputs. Record finding or other in decision and a short justification in reason. Have two reviewers label separately and reconcile disagreements before import. Keep every hash exactly once. The import validates completeness and recomputes passage metrics against those decisions. It does not replace the separate link audit.

~~~sh
python -m research.evaluation.benchmark16 ../archives ../adjudicated16 --offline --adjudicated research/results/decisions.csv
~~~

The frozen results can be viewed without downloading repositories. Run python -m research.reports.science_report to rebuild the report from the shipped results. The older 50-project reproducibility study in research/results/assessment/ measures a different task.
