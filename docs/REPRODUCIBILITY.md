# Computational reproducibility assessment

Version 2 of the crateprep computational profile applies to attached crates exported by crateprep. It is a project-specific set of evidence checks. It does not award an external badge, implement general JSON-LD expansion, certify a provenance profile or establish that a conclusion is correct. The checks are deterministic and work without a model.

## How to use it

In Studio select **Reproducibility**. Before approval the preview uses the current edited fields and included suggestions. A detected execution can be reviewed from the trace check. Accept a record only after checking its source. Metadata edits cannot supply missing code or a missing environment. Correct the source project and import a fresh copy when needed. Approval records a report against the built crate. Download the JSON separately to avoid altering the package. Old exports without a report use the preview until reapproved. Like evidence excerpts, reports can contain sensitive information.

For CLI assessment, unpack the exported crate first. Write reports outside the crate so they do not change its inventory.

~~~sh
crateprep assess examples/recorded-crate > readiness.json
crateprep assess examples/recorded-crate --fail-on-gap
crateprep assess examples/recorded-crate --compare ../separate-run > comparison.json
~~~

Exit status 0 means the requested checks completed without a blocking condition. A failed package check, blocked comparison or different or missing output returns 3. With --fail-on-gap any Gap also returns 3. Input errors return 4. Review items are never automatically signed off.

## Interpretation

Met means the named narrow test passed. Gap means required evidence for this computational profile was absent or invalid under the detector. Review identifies questions requiring judgment. Pending is reserved for integrity before packaging. The status counts have no weights. There is no aggregate quality score. A project with only observational data, licensed external inputs or a different provenance convention may need a different profile.

| Check | Operational criterion | Interpretation |
|---|---|---|
| Required metadata | Title, description, license and date with day precision | Presence does not establish accuracy or permission. |
| Named creators | At least one root author and all author references resolve to names | Check credit and identity manually. |
| Package integrity | Built-in crateprep validation including file membership, size and SHA-256 | Checks consistency with the descriptor. A trusted signature is outside scope. |
| Execution trace | At least one CreateAction and all such actions have completed status, ordered timezone-aware times and attached instrument, object and result references | Reports complete and total actions. Verify the log is authentic and all relevant steps were captured. |
| Result coverage | Distinct files linked by complete actions divided by files under results, output, outputs or figures directories, counting only links to that set | An empty denominator yields null. Inspect unlinked files and results elsewhere. |
| Run instructions | Script invocation resolved against inventory or a recognized workflow command | Check working directories, configuration, ordering and prerequisites manually. |
| Environment | Version text or lockfile and declaration hints for recognized imports | A manifest alone leaves a gap. Check transitive versions, system libraries and hardware. |
| Parameters and randomness | Locate seed and configuration hints | Always review. Record deterministic behavior or applicable seeds and parameters. |
| Acceptance criteria | Check for each recorded result in expectation text or a supported Python assertion | Check whether these address the actual scientific claims. |

## What the workflow checks cover

The assessor never runs project commands. It resolves literal paths only against inventoried paths, relative to a script, document or crate root. A Python or R call resolving to an attached file absent from the corresponding recorded input or output list raises a trace gap and blocks exact comparisons for that run. Conditional branches, intermediate files and helper code can cause false alarms. Dynamic paths and ambiguous names can hide real omissions. A structurally complete trace alone does not establish that the declared inputs were used.

Each recorded instrument defines a scope. Without execution records the detector falls back to scripts named by recognized commands or project-wide documentation. It considers nearby documents and documents explicitly referring to the script or outputs. Commands include common shell invocations and literal R source, knit and render calls. Generic workflow commands still require review. The detector does not resolve an arbitrary shell program, validate all command arguments or build an environment.

Python imports are compared to standard-library names, local modules, common package aliases, manifest text and installation hints. Simple R library and require calls are checked too. Ancestor manifests may legitimately supply dependencies or mask omissions. The detector does not solve version constraints or fully distinguish optional imports and transitive dependencies.

For recorded outputs, the detector looks for a named result and a concrete expectation, or a supported Python comparison assertion that references the file directly or through a simple assignment. A test filename by itself is insufficient. Without recorded output links, criteria remain general hints. Scientific relevance, tolerance selection and statistical agreement always require a reviewer.

Budgets include 160 documents, manifests and test files, the first 64 KiB per document, 30,000 nonempty lines, 64 workflow scopes and the first 256 KiB per analyzed instrument. The report shows at most 12 evidence entries per check. Text matching is primarily English. See crateprep/workflow_checks.py for exact rules. Previously approved web reports retain their original profile until a changed draft is approved again. Use the CLI on an unpacked crate for a fresh assessment without editing.

## Comparing a separate run

Run reviewed code yourself in an appropriate isolated environment. The comparison command reads the directory you supply and executes nothing. Recreate relative paths for the distinct outputs of all complete actions. A comparison is blocked by a failed validation, incomplete recorded action or lack of recorded results. The command rejects the original directory, nested directories and original hard-linked output files. It reports missing files and byte differences separately. Extra files and unrecorded results are outside this comparison. Copies can match without any computation. Different bytes can also represent equivalent findings. Use a domain-specific tolerance or statistical test where appropriate.

To reproduce the included comparison for the fictional, inspected Python example only, from the release directory run

~~~sh
RUN=$(mktemp -d)
mkdir "$RUN/results"
cp -R examples/recorded-crate/data examples/recorded-crate/analysis.py "$RUN/"
(cd "$RUN" && python -I analysis.py)
crateprep assess examples/recorded-crate --compare "$RUN"
~~~

The examples/example-assessment.json report records one matching result despite two documentation gaps. For an independent review, keep the reviewer identity, environment, commands, actual input hashes, observed results and criteria for scientific agreement alongside the report.

## Basis for the checks

- [RO-Crate 1.2 root data entity](https://www.researchobject.org/ro-crate/specification/1.2/root-data-entity.html) informs the descriptive baseline. The crateprep date and file conventions are narrower than the general specification.
- [Process Run Crate](https://www.researchobject.org/workflow-run-crate/profiles/process_run_crate/) informs the instrument, object and result links. This assessment specifically expects attached computational inputs and outputs, with a stricter local rule for timestamps.
- [Sandve et al., Ten Simple Rules for Reproducible Computational Research](https://doi.org/10.1371/journal.pcbi.1003285) informs the environmental, parameter and result checks.
- [ACM SIGSIM PADS artifact evaluation guidance](https://sigsim.acm.org/conf/pads/2026/blog/artifact-evaluation/) motivates separating artifact inspection from independent reproduction.
