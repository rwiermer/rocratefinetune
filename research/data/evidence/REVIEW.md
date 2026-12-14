# Independent passage review

Work alone on a copy of blind-review.csv before discussing any item. Use only the excerpt on the first pass. The DOI is supplied for provenance. Keep the ID unchanged. Enter one lowercase role and a short reason in English for every row. Do not look up model scores, labelling rules or other reviews.

| Role | Decision |
|---|---|
| finding | The authors report an observed outcome, comparison or conclusion of their study, including a null result. |
| hypothesis | The authors state a testable prediction, expectation or question without giving its outcome. |
| method | The passage describes what the researchers did, measured or computed without reporting an outcome. |
| background | Prior work, motivation, general knowledge or a description of dataset contents. |
| uncertain | Essential context is missing or several roles are equally central. Explain why. |

Classify the main assertion. A result with a short methods clause is a finding. A prediction attributed only to prior work is background. Distinguish a measurement procedure from an observed value. A finding label does not imply correctness.

Save as UTF-8 CSV. Keep each initial file intact. An adjudicator should inspect all disagreements and uncertain cases, record the final rationale on a third copy and preserve unresolved cases as uncertain. Keep a separate log of reviewer identities, dates, instructions and conflicts of interest. Never use these rows to tune the model or thresholds.
