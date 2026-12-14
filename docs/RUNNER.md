# Crate Studio 0.20 · Reproduction runner

The CLI can run a small, reviewed Python workflow described by completed RO-Crate actions. Execution is opt-in. The browser, extraction, assessment and the default planning command never run submitted scripts. The runner uses deterministic checks and does not require the Qwen model.

## Try it with the synthetic example

Use a non-root account on a disposable Linux x86-64 worker. Install Python 3.11 or newer, Bubblewrap, util-linux (prlimit), and libseccomp2. The tested host used the Debian library layout, Bubblewrap 0.12.0 and /usr/bin/python3 version 3.13.5. User namespaces must be available. Do not disable host protection to make the probe pass.

From the release directory, work in a virtual environment. Review the plan, clean.py and summarize.py before opting into execution. Use a fresh results directory for each run.

~~~sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
crateprep reproduce examples/verification/crate
crateprep reproduce examples/verification/crate --execute --output .local-work/run-01
crateprep assess examples/verification/crate --compare .local-work/run-01/outputs --science-only
~~~

Both stored outputs should match byte for byte. The claim that station B averaged 13 °C should still contradict the reproduced result of 12 °C. Figure 1 remains unresolved. The fixture contains synthetic run records. A successful local rerun demonstrates that this particular computation returned the stored files on this worker. It cannot establish the validity of the interpretation or independent reproduction by another team.

The new directory contains reproduction.json and, on successful execution, outputs/ with intermediate and final files. A completed mismatch also retains generated files. Failed steps discard staged outputs. Preserve the report and treat output data as untrusted. Do not automatically publish the report, as it includes local project paths, claim IDs, timestamps and file digests.

## Execution contract

- Only intact attached crates with complete, consistent CreateAction records are eligible. Inputs, results and the single Python instrument must be locally attached. No commands from documentation or the model are used. Arguments, notebooks, package installation, R, shell commands and generated scripts are unsupported.
- Steps run in dependency order. A file with a recorded producer always comes from the current rerun. Missing inputs, duplicate producers, cycles and inconsistent timestamps block execution. A declared source with no producer is treated as an input. Inspect the plan for accidental inclusion of reference answers.
- The script runs from /work as /usr/bin/python3 -I -S -B /work/path.py. It receives copies of its declared inputs and its own script read-only. Only individual declared outputs are writable. They start as empty files, so exclusive file creation, temporary files, renames and intentionally empty outputs are unsupported. Each step must finish with code zero and produce all nonempty outputs.
- The runtime is the host's trusted system Python with its standard library and selected system libraries mounted read-only. Some extension modules are unavailable. No pip dependencies, shell, project imports via the working directory, user home or network downloads are supplied. Standard input, standard output and standard error go to the null device.
- The crate must remain unchanged during execution. The planner and runner assume a trusted local administrator, stable input directory and private destination parent. Do not run against writable shares subject to concurrent modification. The runner checks file hashes when staging and again before publishing.

| Per-step limit | Default | Maximum |
|---|---:|---:|
| --wall-seconds | 15 | 120 |
| --cpu-seconds | 10 | 60 |
| --memory-mib (virtual address space) | 256 | 1024 |
| --file-mib (each output) | 4 | 16 |

There are at most 16 steps, 64 input references and eight outputs per step, 128 MiB of selected source files and 64 open file descriptors per process. Upper bounds apply per step or file. Reserve sufficient space for all outputs and staging copies. These are process limits, not whole-host quotas.

## Comparing numbers

Without --numeric, every output must match its original SHA-256. Enable decimal comparisons only on the intended scalar TXT or CSV/TSV columns. Quote arguments containing spaces. Repeat --numeric as needed.

~~~sh
crateprep reproduce examples/verification/crate --execute --output .local-work/run-02 \
  --numeric 'results/means.csv:mean [°C]' --atol 0.01 --rtol 0
~~~

For each selected value, require `abs(observed - reference) <= atol + rtol * abs(reference)`. The reference is the stored output. Tolerances are nonnegative, with rtol below one. The default for both is zero. Decimal inputs are converted to exact fractions. Byte-identical files short-circuit the comparison. Otherwise CSV/TSV headers, column order, row count, row order and all unselected fields must match as parsed. CSV quoting and line endings can differ. The numeric reader supports UTF-8 files up to 1 MiB, 100 columns and 10,000 rows. Missing or nonfinite values in numeric fields and unsupported formats cannot pass a tolerance comparison. The existing assess --compare remains byte-exact. Claim checks also retain their original semantics.

## Automation and provenance

The reproduction report uses schema crateprep-reproduction/1. It records the action graph, original descriptor and file SHA-256s, interpreter and Bubblewrap versions and hashes, kernel, syscall allowlist digest, configured limits, time stamps, arguments, per-step input and output hashes, exit status, comparisons and claim outcomes. It does not capture an entire machine image, pin the complete standard library, or cryptographically attest to the host. A null exit code denotes a wall timeout. Exit codes and statuses are separate from the claim summary.

| Exit | Meaning |
|---|---|
| 0 | Plan only, exact outputs, or accepted numeric comparison |
| 3 | Output mismatch, or an exact rerun claim contradiction when --fail-on-contradiction is set |
| 4 | Invalid plan, unavailable sandbox, timeout or execution failure |

Argument parsing errors use exit 2. Invalid plans can fail before creating an output directory. Execution blocked during preflight writes a report where possible. Exact rerun output with a contradictory claim keeps status exact even when the optional claim gate returns 3. Use claim_checks.counts.rerun_contradictions for this distinction.

## Isolation boundary

Bubblewrap supplies a new mount environment and separate user, PID, IPC and UTS namespaces. Capabilities are dropped, nested user namespaces disabled and a new session created. An allowlist installed through libseccomp denies unlisted system calls, including socket creation, process creation and new threads. Network access is restricted at the syscall layer. This profile does not create a separate network namespace. The runner clears inherited environment variables and does not expose host /proc, the original project directory, external credentials or writable host directories to scripts.

Every execution starts a synthetic preflight that checks socket and process creation denial, read-only script access, blocked creation of undeclared files, absent host files and a writable declared output. There is no host execution fallback. The probe checks selected controls only. This experimental profile shares a kernel with the host and has not undergone an independent security audit. For hostile or sensitive workloads, use a dedicated disposable VM with no secrets and external network restrictions. A script can always copy any data it is allowed to read into its outputs. Review outputs before sharing.

Implementation references include the [Bubblewrap manual](https://manpages.debian.org/trixie/bubblewrap/bwrap.1.en.html), [Bubblewrap security notes](https://github.com/containers/bubblewrap) and [Linux seccomp manual](https://man7.org/linux/man-pages/man2/seccomp.2.html).

## Regression suite

~~~sh
python -m unittest -q
CRATEPREP_TEST_SANDBOX=1 python -m unittest -q
~~~

The second command opts into synthetic integration runs with real isolation and resource limits. The ordinary suite skips those tests. The project fixture's claimed value is deliberately wrong.
