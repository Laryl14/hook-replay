# Hooks Replay v1 automated results

## Install and test

Homebrew Python is externally managed and `pipx` was not installed. From the repository root, the documented venv install succeeded:

```sh
python3 -m venv ~/.local/share/hook-replay/venv && ~/.local/share/hook-replay/venv/bin/pip install ./hooks-cli && mkdir -p ~/.local/bin && ln -s ~/.local/share/hook-replay/venv/bin/hooks ~/.local/bin/hooks
```

`hooks --help` ran from the project and from another directory. The pytest install test built the package into a second clean venv, invoked `hooks` through a symlink on `PATH`, and successfully dispatched a wrapper under `env -i`. Runtime uses only the Python standard library; pytest is a development extra.

The final installed module matched the tracked source byte for byte. Module SHA-256: `5ac240a3fd500fc3f014382c684b7cbcdf22d7b1060d583fabd81e02ecb74803`. Git HEAD at reinstall: `8947b908a4373a2305d517ca0abdd49ddca54791`.

| Area | Passed | What was checked |
| --- | ---: | --- |
| Selection and consent | 32 | Command-level counts, exact/broad/list/regex decisions, duplicates and overlays, malformed JSON, edit before consent, Enter/Y/y/N/EOF, matching marker, and byte-for-byte preservation outside the selected command. |
| Dispatch and contention | 12 | Stdin, stdout, stderr, exit 7 and signal parity; unrelated events; two independent processes competing for one case; concurrent arming; missing/stale pass-through; 8 MiB, 8 MiB + 1 byte, and 9 MiB. |
| Restoration and faults | 18 | Both cancel/claim orders, Ctrl+C, external bytes/mode/symlink/deletion, interrupted arm and restore, SIGKILL after input saved, ENOSPC and EACCES, malformed manifest pass-through, and recovery without retry. |
| Report, replay and privacy | 7 | Six allowlisted fields, version provenance, canaries absent, immutable replay bytes, recorded cwd, corrected output, owner-only store and unsafe-store refusal. |
| Clean install | 1 | Installed entry point, execution from another directory, isolated wrapper interpreter and module. |
| **Total** | **70** | **70 passed in 24.53 s** on macOS 26.3 arm64, Python 3.13.3. |

The installation and rehearsal guide's eight shell blocks also passed `/bin/sh -n`. The automated tests did not run Droid; the separate live evidence covers Effective reload, actual Droid input, and the two-session rehearsal.

## Cold-process timing

`python3 hooks-cli/tests/measure_overhead.py` runs the installed helper from fresh processes on disposable project configs. It compares a direct handler with the same handler launched through an armed wrapper, checks byte length and digest independently, and polls `case.json` at 1 ms for the first reportable state. The benchmark uses a synthetic Read envelope, not an actual large Droid response. Process startup is included; the filesystem cache is not flushed.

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

The final run retains the 8 MiB limit: all seven exact-limit samples saved and delivered identical bytes, and the largest observed wrapped end-to-end time at that size was 181.81 ms. The slower small-input trial is included in the range. These are host observations, not a latency guarantee. The live evidence records the reload timing separately because only Droid's Effective view establishes visible reload.

## Scope and implementation choices

- The prepared journal is the durably written `case.json` phase, with both snapshots persisted before the config swap. The event is published once from an exclusive temporary file without replacing an existing event.
- Selection follows the documented comma and pipe list syntax for identifying conflicts. Only a literal `Read` matcher can be armed. The helper refuses known duplicate sources even if Droid might deduplicate or shadow them, and leaves runtime, managed and plugin resolution to the required manual Effective check.
- The macOS probe tolerates the kernel's automatic provenance attribute and refuses other extended attributes or ACLs rather than dropping them in a config swap. Guarded restore preserves observed edits; a non-cooperating editor can still race the final comparison and rename.
- The public interface does not identify the session that will claim or confirm its version. The report attributes its version to the helper's `droid --version`, not the live session. A killed foreground wait can leave a case armed until explicitly cancelled. A hard-killed wrapper cannot guarantee forwarding or a result and is never retried.
