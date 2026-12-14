# Crate Studio 0.15.0 · Computational profile v2

Open research/results/assessment/report.html offline to compare the two evaluator versions. The earlier results and method are in research/results/benchmark1/. The same 50 projects, source hashes, archived predictions, registry data and paired mutations were used. The checks are deterministic. No model was retrained or repository code executed.

## Results and limitations

| Test population | v0.14 new alerts | v0.15 new alerts | v0.15 false alarms |
|---|---:|---:|---:|
| Original 16 cases × 50 projects | 535/800 | 797/800 | 0/800 |
| Six documentation cases with REPRODUCE.md | 85/300 | 297/300 | 0/300 |
| Six documentation cases with HOWTO.md | 0/300 | 297/300 | 0/300 |
| New Python workflow × 12 projects × six cases | unmeasured | 71/72 | 0/72 |
| New R workflow × 12 projects × six cases | unmeasured | 72/72 | 0/72 |

The primary set has 99.625% recall and 100% observed precision, exceeding the development targets of 90% and 95%. It was used for development. The challenge pairs repeat controls and workflows on different project backgrounds. A score describes defect detection on these cases only. It is not a probability that an arbitrary research project is reproducible. The baseline uses generated crates with test placeholders, including licenses and publication dates. The projects' original workflows were never presumed correct.

All three primary misses involved a nested workflow missing environment information. The tardis root has a conda lock with pandas and neuralecology has a parent environment declaration. The detector accepts ancestor evidence that may not apply to a nested workflow. The new Python workflow had a similar miss in stonerlab/PIQSD-SingleSpinBz. These four misses remained in Review. No control triggered the specific alarm being measured. A negative control can have unrelated gaps.

## Design

See research/results/benchmark1/METHOD.md for primary mutation and scoring definitions. The evaluator counts Gap or a requested comparison mismatch as positive, and Review as a human decision. Precision = TP/(TP+FP) and recall = TP/(TP+FN). A new alert also requires a clear matched control. Keep the primary and sensitivity counts separate. The individual rows are in research/results/assessment/pairs.csv, research/results/assessment/sensitivity.csv and research/results/assessment/transfer.csv. The aggregate primary metrics are in research/results/assessment/summary.json and research/results/assessment/metrics.csv.

The separate experiment uses twelve additional archived research repositories with 875 selected files, disjoint by repository name from the original 50. Selection used the remaining valid ZIPs in an existing research collection. They are outside the previous evaluation, with no claim of exclusion from every prior data collection. The pinned sources and tree checksums are in research/results/transfer15.json. Each was packaged with test-only metadata, then assessed before additions. The baseline results do not have expert ground truth.

For each of those repositories, research/evaluation/transfer_check.py adds two different synthetic workflows in turn. They calculate a maximum from two values, with separate Python/NumPy and R/data.table implementations. The Python case uses an assertion on a read result. The R case uses a documented expectation. Each is tested with a missing package declaration, an invocation of an absent script, an incorrect input link, an incorrect output link, a check of the wrong result and a missing invocation. Controls and mutants pass the built-in inventory check. Their timestamps, data and results are fixtures. The 144 pairs test transfer to different repositories and templates. They do not measure naturally occurring error rates.

After the first pass, inspection of the original Pakillo/exclosures-Almoraima README uncovered R Markdown render commands that the parser overlooked. Literal render, knit and source calls are now recognized. research/results/transfer-initial/ preserves the pre-fix outcomes. All 144 paired outcomes remained identical after this change. A prospective, independently adjudicated evaluation is still needed for claims about scientific validity.

## Reproduction

From the repository root with Python 3.12, run the tests and regenerate the existing dashboard offline.

~~~sh
python -m unittest -q
python -m research.evaluation.benchmark15 ../archives research/results/assessment --report-only
~~~

To rebuild from source snapshots, use a fresh output directory. The scripts fetch missing archives by commit and verify their trees. Add --offline to the first two commands when a cache of COMMIT.zip files is available. The upstream archives are excluded from this release. Allow several GB of temporary space.

~~~sh
python -m research.evaluation.benchmark15 ../archives ../results --jobs 3
python -m research.evaluation.transfer_check ../archives ../results
python -m research.evaluation.benchmark15 ../archives ../results --report-only
~~~

See REPRODUCIBILITY.md for the static analysis limits and interpretation of the checks. The current CLI and web UI use profile v2. The benchmark runner and interactive report ship in the full archive.
