# Crate Studio reproducibility benchmark 1

This package freezes the 0.14.0 evaluator and adds a benchmark runner, tests and results. Open research/results/benchmark1/report.html offline. No model or live repository access is needed to explore the results. The command-line and web app behavior are unchanged.

## Findings

Of 800 primary defects, 535 triggered the target check. Of 265 misses, 215 still required review and 50 were marked Met despite pointing to an unrelated input file. Manual review remains important. No targeted primary control raised an alert. The perfect observed precision is specific to these matched controls. This is a diagnostic challenge, not an estimate of defect prevalence or real-world precision.

The nine fully detected cases covered payload deletion, corruption, missing license, missing input file, missing input link, reversed times, missing output link, absent comparison output and changed comparison output. Missing environment documentation triggered 45/50 alerts and missing acceptance criteria 40/50. Five other cases produced zero new alerts each. These were a wrong but resolvable input, missing instructions, a command targeting a missing script, an undeclared package despite a versioned runtime and an unrelated test replacing the expected result.

The issue with command recognition was confirmed in a focused test. A Python version line alone is classified as command evidence. The detector also looks at project-wide hints, so material from other workflows can hide local omissions. Treat the absence of an alert cautiously.

## Population and controls

The runner uses 10 public, 30 holdout and 10 research fixtures in research/results/whole/projects.json. They are a convenience sample, with many R packages. The benchmark verifies archived source tree hashes, the frozen semantic prompt, selected payload and generated descriptor against whole/verified.json. No repository code runs. No new external conformance validation was performed. The 50 benchmark crates have 9,607 files. Every crate used test placeholder values for missing license and publication date, two also for description. No crate carried an exported root author or CreateAction. These findings describe generated packages, not evidence that the underlying research lacks authors or execution history.

The first three primary cases modify the rebuilt crate directly in a fresh copy. The two payload cases use the largest attached file, with ties broken by path. For all other cases, a copy also receives a controlled study under benchmark_probe with input values 2 and 4, a short Python script requiring pandas, a declared result of 3.0, an unused input, documentation and an explicitly synthetic action. These files are never represented as observations from the original study. The comparison directory contains constructed bytes. No scientific analysis or independent reproduction was attempted.

Each case alters one aspect of the target relative to a matched control. Except where testing corruption, the benchmark records added files and their hashes. The probe checks the ability of a crate-wide detector to notice a defect affecting one workflow. The guide filename rotates only in the sensitivity experiment. After an exploratory run with three guide names distributed across projects, all three names were tested on every project for the six documentation cases. README.md forms the primary condition. REPRODUCE.md and HOWTO.md supply 600 additional pairs. The latter is not scanned by this evaluator. The study is exploratory and the same projects and controls recur. Do not treat 1,400 pairs as independent studies.

## Scoring and files

Each pair uses a preassigned check, ignoring unrelated alerts. Gap or comparison mismatch is positive. Review means a human must decide and counts as no automatic detection. Blocked comparisons are not output mismatches. Clean refers only to the targeted condition. The benchmark compares project-level signals against a known local change. A control alert is a false alarm for that challenge, not necessarily a wrong warning about another part of the project.

- research/results/benchmark1/baselines.csv contains original statuses, test-only fields, revisions, source URLs and descriptor hashes.
- research/results/benchmark1/pairs.csv gives the primary 800 before/after outcomes. research/results/benchmark1/sensitivity.csv gives both additional filename conditions.
- research/results/benchmark1/metrics.csv and summary.json record confusion counts and ratios. Precision is TP/(TP+FP), recall is TP/(TP+FN). Undefined ratios are blank or null. A new alert requires a clear control and flagged defect. A pre-existing alert receives no credit under this measure.
- research/results/benchmark1/report.html includes the rows and all filters inline. The evidence explorer reports raw status transitions, not project excerpts.

## Reproduce from the repository root

Use Python 3.12 and follow the [benchmark guide](../../../docs/BENCHMARK.md).

~~~sh
python -m unittest -q
python -m research.evaluation.benchmark15 ../archives research/results/assessment --report-only
python -m research.evaluation.benchmark15 ../archives ../fresh-results --jobs 3
~~~

The second command regenerates the dashboard and metrics from the included CSVs. The third downloads missing archives from GitHub by commit. Append --offline to require an existing cache of COMMIT.zip files. Upstream availability may change. The release includes the revision manifest and frozen registry records, excluding upstream repository archives. Two full local passes using the pinned cache produced byte-identical baselines, primary rows, sensitivity rows, metrics and summary. The full run uses temporary working copies. Allow at least 3 GB of free storage. Use a fresh output directory.

## Priorities

1. Parse commands and their paths, separate runtime declarations from invocation, and search additional guide names.
2. Scope evidence to each workflow. Check dependencies against imports and require links between tests and the specific expected outputs.
3. Compare recorded inputs to static file access evidence. Escalate ambiguous paths for review. Test changes with new projects and independently labeled defects before making claims about general accuracy.
