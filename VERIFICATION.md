# Crate Studio 0.19 · Verifying reported numbers

A reviewer can now follow a reported value from the passage to a specific result record, then back through processing steps and inputs. The checker reads attached files locally. It never launches a project, runs its tests, follows external URLs or asks the language model to calculate a value.

## Try the worked examples

Install the wheel and run the following from the full release directory.

~~~sh
python -m pip install dist/rocratefinetune-0.19.0-py3-none-any.whl
crateprep-web
crateprep assess science/example-crate --science-only
crateprep assess verification/crate --science-only
crateprep assess verification/crate --science-only --fail-on-contradiction
crateprep assess verification/crate --compare verification/rerun --science-only
~~~

In the browser, open **Claims**. The built-in station example has a script reading four temperatures and writing two group means. An unaccepted run appears as an inferred link. Accept the execution suggestion in Suggestions and reopen Claims to see the recorded action. Both means agree with a simple arithmetic check, but the result header omits the unit. This yields a numeric match with a unit warning. The second passage cites an unresolved figure.

To review another file, enter an inventoried path in **Supporting file** and click **Refresh evidence**. The review JSON includes the current selection and notes. Approval recomputes the assessment for the actual exported graph. These private review files may contain source excerpts and values. They stay outside the published crate. Open a new extraction for older saved projects.

The separate verification/crate example is a synthetic two-stage fixture with deliberately inconsistent results. Both records and rerun files are illustrative. No independent execution took place.

| Claim | Stored output | Mock rerun | Assessment |
|---|---|---|---|
| Station A mean 11 °C | 11 °C, record 2 | 10 °C, record 3 | Stored match, rerun contradiction |
| Station B mean 13 °C | 12 °C, record 3 | 12 °C, record 2 | Contradiction in both |
| Difference in Figure 1 | No attached figure | Unavailable | Unresolved |

The raw input passes through clean.py, intermediate/clean.csv and summarize.py before reaching results/means.csv. The two stored arithmetic means agree with the cleaned input. The deliberately incorrect claim concerns station B. Group keys keep the comparison aligned when the rerun swaps row order. See verification/example.json for the full result.

## Interpreting the report

Look under science.claims[].trace, or claims[].trace with --science-only. The verification counts summarize candidate passages. They count repeated references separately. The existing readiness score stays unchanged. The optional 0.18 model can classify passages but cannot approve or suppress checks.

| Trace state | Meaning |
|---|---|
| recorded | All discovered steps have attached files, an instrument and ordered completion records. This is a declaration of execution. |
| inferred | One or more steps rely on static reads and writes. File access alone cannot prove data dependence. |
| incomplete | A missing producer, competing writers, inconsistent timing, cycle, missing input, conflicting access or traversal limit needs review. |
| unresolved | No unique attached result was selected or the output budget was exhausted. |

The trace retains action IDs, input paths, script and output names, and available source locations. Non-produced inputs are treated as leaves. Paths in results, output, outputs, intermediate or derived folders require a producer. Other unrecognized intermediate files can therefore appear as raw inputs. Static analysis covers supported literal file operations in Python, R, R Markdown, Quarto and Python notebooks. Dynamic paths, shell commands and conditional execution can leave links uncertain. A run must be included in the assessed graph to count as recorded. Inspect file integrity separately.

## Numeric scope

The checker accepts narrow, whole-sentence English patterns. Examples include “We found a mean of 17 in results/n.txt.” and “We found that the mean for station B was 12 °C in results/means.csv.” It also supports the paired station comparison in the demo. Exact decimal equality is used. TXT contains one scalar. CSV and TSV require a named metric column, optionally followed by a unit in square brackets, and exactly one matching row. Record numbers start at one including the header. Each inspected output includes a SHA-256 digest.

- **match** or **contradiction** compares exact values when units agree or neither side declares a unit. A reversed ordering in the paired pattern is also a contradiction.
- **numeric_match** or **numeric_difference** means only one side declared a unit. Confirm units manually.
- **unchecked** covers incompatible units, duplicate keys, uncertain wording, unsupported formats and other cases without a reliable comparison. No unit conversion, uncertainty modelling or rounding tolerance is applied.
- **recalculation** is a separate unweighted arithmetic mean of the matching rows in a single two-column direct input with a recognizable measurement unit. Fractions preserve exact arithmetic. Investigate differences before drawing conclusions about filtering, missing values or weighting. This calculation does not validate upstream cleaning.
- **rerun** retains the byte comparison and independently looks up the claimed value in a separate rerun directory when the existing integrity and provenance checks allow it. The CLI accepts reruns, while the browser checks the imported files.

The inspection budget is 128 scripts of at most 256 KiB each, 256 accesses per script, 12 levels, 32 steps, 64 inputs per step, and 100 claim targets. Numeric files are limited to 1 MiB, 100 columns and 10,000 data records. Check warnings and unresolved claims before interpreting counts.

## Automation

The optional --fail-on-contradiction flag returns exit code 3 for exact contradictions in candidate claims. The existing integrity and rerun failures also return 3 independently. A missing unit, unchecked claim or exploratory mean discrepancy alone does not trigger the new gate. The last two worked example commands intentionally return 3. Use the JSON to distinguish failure causes.

Run python -m unittest -q from the source directory. The fixture and regression cases test supported behaviours. They provide no estimate of real-world claim coverage or independent scientific reproducibility.
