# Crate Studio · rocratefinetune 0.21.0

Review an extraction in your browser and generate an attached RO-Crate. Version 0.20 adds an [opt-in Python reproduction runner](docs/RUNNER.md) for Linux x86-64. [Claim verification](docs/VERIFICATION.md) remains available without executing projects. The optional classifier remains at 0.18. See [training and evaluation](docs/FULLTEXT.md). No JavaScript build, API key or external server is required.

## Sensitive projects

On Linux x86-64 with libseccomp, run `crateprep-web --offline` or set `CRATEPREP_OFFLINE=1` for both CLI and Studio. The server prints a loopback URL and leaves browser launch to you. Read the [offline deployment guide](docs/OFFLINE.md) before importing sensitive files. See the [five local CPU configurations](research/results/local21/) and [blind repository review](research/results/local21/blind.csv).

## Quick start

Use Python 3.11 or 3.12. Run from the repository root.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
crateprep-web
```

On Windows use `py -3.12 -m venv .venv`, then `.venv\Scripts\Activate.ps1` in PowerShell. For a wheel-only installation, replace the dot with the wheel filename. Installation fetches PyYAML if missing. The app opens http://127.0.0.1:8765/ and runs until Ctrl+C. Use --no-open, --port or --workspace to change startup. Use one process per workspace.

## Where things live

| Task | Start here |
| --- | --- |
| Change extraction, CLI commands or export | [Application map](crateprep/README.md) · [CLI](crateprep/__main__.py) · [Extractor](crateprep/core.py) · [Exporter](crateprep/export.py) |
| Change browser review | [Python server](crateprep/web.py) · [Frontend](crateprep/studio/) |
| Check reproducibility | [Assessment](docs/REPRODUCIBILITY.md) · [Claim verification](docs/VERIFICATION.md) · [Sandbox runner](docs/RUNNER.md) |
| Train or evaluate models | [Research workflow](research/README.md) · [Benchmark library](cratebench/) · [Adapters and licenses](models/) |
| Try a sample or run checks | [Examples](examples/) · [Tests](tests/) · [Developer tools](tools/) |
| Find detailed instructions | [Documentation](docs/README.md) |

## Review a project

1. An empty workspace opens a fictional coastal station demo. Select New extraction to import a folder or ZIP. The app removes a single enclosing folder from ZIP entries. For an R package, mark the root explicitly. Extraction runs in a queue with one worker. Leave the app running while you review another project.
2. Select a field or Evidence. Check the original value or excerpt, source path, line or structured location, rule and checksum where available. Resolve competing source values before approval. The title, description, license and publication date (YYYY-MM-DD) are required. For the fictional demo you can try CC-BY-4.0 and 2026-03-08. Supply actual publication details for your own projects.
3. Review Suggestions. Only checked proposals enter the crate. Editing includes a proposal. You can revise research labels, file descriptions, resource licenses, titles and creator details where supported. Static relationships, rights notices and workflow records can be included or excluded as units. Add an extra personal creator, method or domain under Metadata. Manual tags replace matching suggestions. Domain and method are exported as keywords.
4. Save draft explicitly before switching projects. A stale browser revision cannot overwrite a newer save. The workspace holds the latest review and original extraction, without a full history of drafts.
5. Check Files and extraction notices. All inventoried payload files are included. Remove unwanted material from a clean source copy and import again if necessary. Review & export requires confirmation and runs built-in validation. Download the attached crate ZIP, JSON-LD descriptor or a separate review JSON with the extraction, evidence, scores and decisions. Saving changes requires fresh approval. The checks cannot establish scientific truth, publication rights or compliance with every external profile.

## Evaluate reproducibility

Open Reproducibility before or after approval, or run `crateprep assess examples/recorded-crate`. Use `--compare /path/to/rerun` for exact output checks. See [Assessment guide](docs/REPRODUCIBILITY.md) for all nine criteria, CI behavior and limitations. The bundled report is examples/example-assessment.json.

## Live inference

The demo uses recorded scores from the balanced Qwen2.5 1.5B adapter, guarded by a prompt hash. Imported projects use deterministic rules by default. From the full release, in the activated environment, run

```sh
python -m pip install ".[train]"
python -m tools.download large
crateprep-web --base big --adapter models/balanced
```

The separate download fetches the pinned base model (about 3 GB). If already available use its local path. The app loads weights on first selected use and runs inference on CPU. With the balanced policy, the two semantic classification scores describe model preference among allowed labels. They are not calibrated accuracy estimates. The threshold, evidence checks and rule preference affect which suggestions are offered. Click a score with a matching suggestion to inspect its evidence. Edits do not rescore the model. Plain rules and unscored outputs have no percentage. No training happens during review.

## Data handling and limits

Use on a trusted single-user workstation with trusted project inputs. The server binds to IPv4 loopback, with no user accounts or encrypted storage. Do not expose it through a network proxy. No source code is executed during extraction. The web workflow does not contact registries. A folder upload or ZIP copies all submitted files, including files later skipped by the scanner. Remove credentials, private records and irrelevant folders in advance. Limits are 10,000 files and 512 MiB total unpacked, with a similar request size limit. Encrypted ZIPs and ZIP symlinks are rejected. Use the CLI for larger projects. A workspace requires space for source files, state and temporary export copies. The default is ~/.crateprep-studio. The trash button deletes the local project copy and its review after confirmation. The source project and downloaded files are unaffected. Review records can contain sensitive excerpts.

## Review scientific evidence

Select **Claims** in a new extraction. The fictional station demo includes two candidate passages. For previously imported projects, start a fresh extraction. [Scientific review](docs/SCIENCE.md) explains the limits, optional PDF support and reviewer workflow. See [the pilot report](research/results/science/report.html) for the earlier evaluation. The earlier workflow benchmark remains separate.

~~~sh
crateprep assess examples/science --science-only
crateprep assess examples/science --base big --adapter models/balanced --science-only
~~~

## Assessment benchmark

See [Benchmark methods](docs/BENCHMARK.md) for the 50-project benchmark and a separate 12-repository evaluation of the earlier workflow checks and [the interactive report](research/results/assessment/report.html) for the results.

## Development

From the repository root, run `python -m pip install -e .` and `python -m unittest -q`.
For the optional browser check, install Playwright, then run `python -m playwright install chromium` and `python -m tools.browser_check`.
Build a wheel with `python -m pip wheel . --no-deps -w dist`.

See the [developer guide](docs/HANDOFF.md) and [release history](docs/history/). Historical commands and the v0.19.0 checksum manifest refer to their original layouts.
