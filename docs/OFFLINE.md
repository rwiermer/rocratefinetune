# Operating Crate Studio with sensitive projects

The application can scan, enrich, review, export and assess without external services. Since 0.21, use the process network lock on Linux x86-64 where external connections are unacceptable. Set it in the launch environment so that a missing command-line option cannot silently change the policy.

## Provision before import

On a connected build machine with the same OS, Python version and CPU architecture, build the wheel and collect the dependencies you need. Use a clean wheelhouse. Record and verify the checksums through a trusted channel. Run these steps before bringing any private files into the environment.

```sh
python -m pip wheel . -w wheelhouse
# Optional model dependencies and base weights
python -m pip wheel '.[train]' -w wheelhouse
python -m tools.download large
sha256sum wheelhouse/* big/* models/balanced/* > manifest.sha256
```

Transfer the wheelhouse and, for local inference, the verified weights, adapter, policy, run metadata and licenses. Include libseccomp.so.2 in the Linux image. Install with no index access. Create a private, persistent workspace outside the submitted project.

```sh
sha256sum -c manifest.sha256
python -m pip install --no-index --find-links wheelhouse 'rocratefinetune[train]==0.21.0'
umask 077
export CRATEPREP_OFFLINE=1
crateprep-web --workspace "$HOME/private-studio" --base big --adapter models/balanced
```

For rules only, skip both optional commands and omit the weights from the checksum manifest. Install `rocratefinetune==0.21.0` and omit both model flags. The wheel does not contain the example crates or research scripts.

Studio prints a loopback URL. Use a managed local browser profile with extensions, sync, remote translation and cloud-assisted features disabled according to institutional policy. The locked server never launches a browser. Keep the port private. The application is intended for one trusted local user per machine or isolated session.

## Command-line checks

From the checkout, these examples use fictional data. Put state outside the project.

```sh
export CRATEPREP_OFFLINE=1
crateprep scan examples/recorded --state .local-work/state
crateprep enrich --research --state .local-work/state
crateprep inspect --state .local-work/state
crateprep assess examples/recorded-crate
```

For a single invocation use `crateprep --offline assess PATH` or `crateprep-web --offline`. The lock rejects `--resolve-dois` and `--online` before reading the project. A frozen DOI cache is allowed. A missing library, unsupported platform or rejected kernel filter stops startup. A missing model must be provisioned locally. The standard unlocked CLI still requires explicit flags for remote DOI lookup or network-enabled independent validation.

## Scope of enforcement

The CLI installs a process-wide seccomp filter before project operations. Studio first creates its IPv4 loopback listener without a DNS lookup, then installs the filter before opening the workspace. The filter denies new sockets, connection attempts and new io_uring instances. Worker threads and subprocesses inherit restrictions. Accepted browser connections remain usable. Model hub offline and telemetry opt-out flags are set before loading weights.

Start with trusted binaries, local model directories and no inherited communication handles. The filter cannot revoke existing descriptors or prevent writes to network-mounted or synchronized storage. It does not govern the browser, other processes, direct Python library calls, download tools, or unrelated research commands. Use an isolated host, container or job-level network policy as the outer boundary. External filesystems and logs need their own governance.

Extraction state, uploaded copies, drafts, saved evidence and reports may all contain sensitive material. Use encrypted storage, define retention and backup deletion procedures and remove workspaces when reviews close. Deleting a project does not guarantee erasure of filesystem snapshots or exported copies. Keep human decisions explicit. Do not feed private corrections into training by default.

## Deployment profiles

| Environment | Recommended setup |
| --- | --- |
| Laptop | Start with rules. Use the local adapter if memory permits. On macOS or Windows use a supported isolated Linux x86-64 VM for the kernel lock. |
| Institutional server | Use a separate account and isolated network and storage per reviewer. Run the CLI in batch or Studio in a private desktop session. Keep loopback private and avoid shared browser profiles. |
| HPC | Pre-stage dependencies and weights on approved storage. Use a CPU job with private scratch and no external network. Run the CLI with the lock, copy reviewed outputs to approved storage and clean up scratch. Validate GPU drivers separately before deploying on accelerators. |

See the [CPU measurements](../research/results/local21/) for sizing. Peak process RSS excludes other programs and may include mapped pages. Leave headroom for project size and concurrent jobs.

## Verification

Run `CRATEPREP_TEST_SANDBOX=1 python -m unittest -q tests.test_offline21` on a disposable Linux worker. It exercises CLI operations, a live loopback HTTP request, an existing socket, an existing worker thread, child processes and explicit network option conflicts. An organization can additionally monitor egress at the host boundary during acceptance testing.
