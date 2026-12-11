# What the Hooks Replay v1 automated tests covered

The tested build passed **70 tests in 24.53 s** on macOS 26.3 arm64 with Python 3.13.3. This page records the test and benchmark for that build, not results for the current checkout. For checks with an actual Droid session, see the [v1 live rehearsal](../evidence/v1/EVIDENCE.md).

## Install and test

The test host used Homebrew Python, which is externally managed, and didn't have `pipx`. This command installed the tested `hooks` build from the repository root:

```sh
python3 -m venv ~/.local/share/hook-replay/venv && ~/.local/share/hook-replay/venv/bin/pip install ./hooks-cli && mkdir -p ~/.local/bin && ln -s ~/.local/share/hook-replay/venv/bin/hooks ~/.local/bin/hooks
```

`hooks --help` ran from both the project and a different directory. The install test built the package in a second clean virtual environment, ran `hooks` through a symlink on `PATH`, and dispatched a wrapper under `env -i`. The helper uses the Python standard library at runtime. Pytest is a development extra.

The installed module matched the tracked source byte for byte. The Git revision at reinstall was `8947b908a4373a2305d517ca0abdd49ddca54791`, and the module SHA-256 was `5ac240a3fd500fc3f014382c684b7cbcdf22d7b1060d583fabd81e02ecb74803`.

## Test results

| Area | Passed | What was checked |
| --- | ---: | --- |
| Selection and consent | 32 | Command-level counts, exact/broad/list/regex decisions, duplicates and overlays, malformed JSON, edit before consent, Enter/Y/y/N/EOF, matching marker, and byte-for-byte preservation outside the selected command. |
| Dispatch and contention | 12 | Stdin, stdout, stderr, exit 7 and signal parity; unrelated events; two independent processes competing for one case; concurrent arming; missing/stale pass-through; 8 MiB, 8 MiB + 1 byte, and 9 MiB. |
| Restoration and faults | 18 | Both cancel/claim orders, Ctrl+C, external bytes/mode/symlink/deletion, interrupted arm and restore, SIGKILL after input saved, ENOSPC and EACCES, malformed manifest pass-through, and recovery without retry. |
| Report, replay and privacy | 7 | Six allowlisted fields, version provenance, canaries absent, immutable replay bytes, recorded cwd, corrected output, owner-only store and unsafe-store refusal. |
| Clean install | 1 | Installed entry point, execution from another directory, isolated wrapper interpreter and module. |
| **Total** | **70** | **70 passed in 24.53 s** on macOS 26.3 arm64, Python 3.13.3. |

The eight shell blocks in the guide at the time also passed `/bin/sh -n`. The automated suite didn't run Droid. The separate live rehearsal checked **Effective**, actual Droid input, and two sessions using the same project.

## Cold-process timing

`python3 hooks-cli/tests/measure_overhead.py` runs the installed helper in fresh processes against disposable project configurations. It compares the same handler with and without the wrapper, checks byte length and digest independently, and polls `case.json` at 1 ms for the first reportable state. The benchmark includes process startup and uses a synthetic Read envelope, not an actual large Droid response. It doesn't flush the filesystem cache.

Seven paired trials per input size, final installed build. Values are median (minimum–maximum) in milliseconds:

| Measurement | 256 bytes | 8,388,608 bytes (8 MiB) |
| --- | ---: | ---: |
| Direct child start | 28.73 (23.56–37.50) | 24.91 (23.31–35.28) |
| Wrapped child start | 94.13 (86.64–263.51) | 146.78 (138.84–160.61) |
| Added child-start time, paired | 65.95 (56.63–226.91) | 119.74 (111.50–137.30) |
| Direct end to end | 34.88 (28.67–42.43) | 78.37 (74.37–87.31) |
| Wrapped end to end | 105.94 (98.05–296.33) | 164.12 (156.26–181.81) |
| Added end-to-end time, paired | 72.51 (63.51–254.03) | 85.32 (76.60–107.44) |
| Child finish to reportable manifest | 5.21 (3.43–17.61) | 4.91 (4.25–6.22) |
| Reportable manifest to `hooks report` exit, including a new CLI process | 72.42 (49.31–198.93) | 55.54 (52.31–67.25) |

All seven samples at the 8 MiB limit saved and delivered identical bytes. At that size, the largest wrapped end-to-end time was 181.81 ms. The small-input range includes the slower trial. These measurements don't guarantee latency on another host. See the live evidence for visible reload timing, which the benchmark doesn't measure.

## Behavior of the tested build

- The prepared journal is the durably written `case.json` phase, with both snapshots persisted before the config swap. The event is published once from an exclusive temporary file without replacing an existing event.
- Selection uses comma and pipe lists to identify conflicts, but can arm only a literal `Read` matcher. The build refused multiple matching commands and known duplicate sources even if Droid could deduplicate or shadow them. The operator checked **Effective** for runtime, managed, and plugin sources. For today's picker and refusal rules, see [Supported hook configuration](../docs/cli-reference.md#supported-hook-configuration).
- The macOS probe tolerates the kernel's automatic provenance attribute and refuses other extended attributes or ACLs rather than dropping them in a config swap. Guarded restore preserves observed edits; a non-cooperating editor can still race the final comparison and rename.
- The public interface does not identify the session that will claim or confirm its version. The report attributes its version to the helper's `droid --version`, not the live session. A killed foreground wait can leave a case armed until explicitly cancelled. A hard-killed wrapper cannot guarantee forwarding or a result and is never retried.
