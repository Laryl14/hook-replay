# Standalone Hooks Replay v1: implementation handoff

**Historical implementation plan.** This handoff translated the [standalone design](hooks-replay-v1-standalone-design.md) into work to build and verify. “Planned” describes the requirements at that point, not the current CLI. See the [current guides](README.md#get-started) for usage and the [release evidence](evidence/v1/EVIDENCE.md) for recorded results.

## Starting point
- **Prototype:** `arm-restore-demo/hook_replay.py` provided `list` and `arm PostToolUse/Read <case>` for the literal `"Read"` matcher. It swapped the configuration atomically, saved snapshots, claimed under `flock`, and restored the file after capture or cancellation. A stale wrapper passed through. The prototype also had a six-field result and `replay <case> <cmd>`.
- **Verified live on Droid 1.27.0, happy path only:** criteria 4 to 7, plus restore after capture and cancel (exact bytes, mode 0644).
- **Planned for this handoff:**
  - Guided `[Y/n]` prompt with generated case names.
  - Case marker shown in Effective.
  - Matcher and overlay ambiguity checks.
  - Private store outside the checkout.
  - Versioned manifest with separate capture and restore states, a recovery journal, and `recover`.
  - Bounded input capture, with incomplete and failed cases recorded.
  - Version provenance in the report, and `replay --original`.
  - Automated tests and fault injection.
  - Live checks for criteria 1 to 3.

The handoff kept the prototype, `demo/`, and earlier `evidence/` as reference material.

## Planned deliverables
```
hooks-cli/
  pyproject.toml        # stdlib-only, [project.scripts] hooks = "hooks_replay:main", pytest as dev extra
  src/hooks_replay.py   # single implementation module
  tests/                # pytest suite
  README.md             # one install command, usage, demo rehearsal commands
live-demo/              # disposable project: .factory/hooks.json, handler.py (with audit), fixed.py, fixtures
evidence/v1/EVIDENCE.md # criteria 1–8 table: test, observed result, pass/fail (+ automated results)
```
**Installation plan:** Document one command after testing the host. Homebrew Python blocks plain `pip install` because it's externally managed. The proposed paths were `pipx install ./hooks-cli` if available, or `python3 -m venv ~/.local/share/hook-replay/venv && …/pip install ./hooks-cli && ln -s …/bin/hooks ~/.local/bin/hooks` otherwise. The [automated results](hooks-cli/AUTOMATED-RESULTS.md#install-and-test) record which path worked.

**Wrapper invocation:** the wrapper never relies on PATH, aliases, or an activated venv. It embeds the absolute interpreter (`sys.executable`) and the absolute module path, so it runs with `-I`:
`: hr-<marker>; exec '/abs/python' -I '/abs/hooks_replay.py' _dispatch '<case-dir>' '<original command>'`

## Planned architecture
```mermaid
flowchart LR
  CLI[hooks CLI] -->|swap cmd| CFG[.factory/hooks.json]
  CFG -->|async reload| D[Droid]
  D -->|Read stdin| W[_dispatch wrapper]
  W -->|claim/save| S[Private store]
  W -->|same bytes| H[Original handler]
  W -->|guarded restore| CFG
  S --> R[report / replay]
```
- **Store:** `~/Library/Application Support/hook-replay/<project-id>/<case>/`.
  - `project-id` is a hash of the project config's realpath. `HOOK_REPLAY_HOME` overrides the location for tests.
  - Directories are 0700 and files 0600 from creation, using `O_EXCL`/`O_NOFOLLOW`.
  - The helper refuses symlinks and foreign ownership.
- **Manifest (`case.json`, schema v1):**
  - name, marker, project path, original command, cwd.
  - Droid version and its source (absolute `droid` path from the helper, flagged as unconfirmed for the session).
  - `capture` state: `prepared → waiting → claimed → input_saved → complete`, or `cancelled`, `incomplete`, or `failed`.
  - `restore` state, tracked separately: `not_needed`, `pending`, `restored`, or `needs_recovery`.
  - Snapshots: `original.json`, `armed.json` and mode. Also `event.json`, which is immutable, and `result.json`.

## Planned behavior by component
1. **Selection (criteria 1 and 3)**
   - Before coding this, re-read the public hooks docs for the config sources and matcher syntax.
   - Parse `.factory/hooks.json` as strict JSON. JSONC or malformed JSON is reported as unsupported, with no write.
   - Count commands, not groups, under `PostToolUse`:
     - Exact `Read` counts as a match.
     - `*`, an empty matcher, or a missing matcher is a broad match and also counts.
     - A pipe list with an alternative equal to `Read` counts.
     - Other regex-like matchers are unclassified, so the helper refuses.
   - Arming requires exactly one match, and it must be an exact-`Read` command.
   - The helper also refuses when it finds a known overlay or duplicate. That covers other project or user files with hooks matching Read, per the docs, and a command that is already wrapped.
   - The refusal message says capture requires exactly one matching command and why. The file is not touched.
2. **`hooks capture` (criteria 1 and 2)**
   - Shows "After Droid reads a file", the command (control characters escaped), and `PostToolUse/Read`.
   - Then asks: "Capture the next run of this hook? [Y/n]".
   - N or EOF exits with no case and no write.
   - Enter or Y does the following, in order:
     - Takes the project lock.
     - Re-checks the selection, bytes and mode.
     - Writes the snapshots and a `prepared` journal.
     - Does an atomic sibling replace that keeps the mode, then verifies the result.
     - Sets the case to `waiting`.
   - Then prints the case name, "Installed on disk.", the marker, the Effective check instruction, and "Waiting for the next file read. Continue working in Droid."
   - Stays in the foreground, polling local state only, and prints capture, result and restore progress. Ctrl+C cancels.
   - If a case is already outstanding, it shows that case instead of arming a new one.
3. **Wrapper `_dispatch` (criterion 4)**
   - Claims under the lock (`waiting → claimed`), then releases the lock.
   - Reads stdin up to a limit (default 8 MiB, tuned after measurement).
   - Validates `hook_event_name` and `tool_name`. If validation fails, it reverts the claim to `waiting` and forwards the input.
   - Saves the event with `O_EXCL`, then runs the guarded restore, then runs the child once with the same bytes.
   - Records the exit status or signal and sets `complete`.
   - If the input is over the limit, it forwards the buffered prefix plus the rest of the stream and marks the case `incomplete`, saving no event.
   - A stale, cancelled, or missing case runs `execv /bin/sh -c original` directly.
   - It writes nothing to the child's stdout or stderr, and passes the child's exit status or signal through.
4. **Guarded restore, cancel and recover (criterion 5)**
   - Writes the original back only if the file matches the armed snapshot and mode.
   - If the file already matches the original, it marks the case restored.
   - Otherwise it marks `needs_recovery` and keeps the edit and both snapshots.
   - `hooks cancel [case]` is serialized against the claim. If the claim already won, it reports "already claimed".
   - `hooks recover [case]` and every helper start reconcile any `prepared` journal or half-restored case. It never re-arms and never invents a result.
5. **Report (criterion 8)**
   - `hooks report [case]` runs only for `complete` cases.
   - It prints exactly six fields: event, tool, droid_version (annotated with its source if unconfirmed), invocations=1, live exit status, and Read result type.
   - No paths, commands, hashes, or values.
6. **Replay (criteria 6 and 7)**
   - `hooks replay [case] --original` or `hooks replay [case] -- <cmd…>` replays only `complete` cases.
   - It feeds the saved bytes and uses the recorded cwd.
   - It never modifies `event.json`.
7. **Other commands:**
   - `hooks status [case]` shows capture and restore states separately.
   - `hooks delete <case>` removes a case explicitly.
   - When exactly one case exists, it is used by default.

## Planned automated checks

Run pytest with temporary projects and fake handlers. Launch the wrapper as a subprocess to compare its behavior against the original command.
- **Selection:** zero matches, one match, two commands in one group, two groups, a broad or pipe matcher, an unclassified regex, JSONC or malformed JSON, an already wrapped command, an overlay file, and a command edited between inspect and consent. In each refusal case, bytes and mode stay unchanged and no case is created.
- **Consent:** Enter, Y, y, N, and EOF; check the waiting text and marker; check that only the target command changes.
- **Wrapper:**
  - Byte parity on stdin; parity on stdout, stderr and exit (including JSON stdout and signals).
  - A non-Read event leaves the case waiting.
  - Two concurrent dispatches give one capture and two child runs.
  - Stale-case pass-through.
  - Oversize input gives an incomplete case, with the full stream forwarded once.
- **Races and faults:**
  - Cancel against claim (both orders).
  - External edit before restore, giving `needs_recovery` with the edit kept.
  - Crash points during arm and restore (monkeypatch), followed by `recover`.
  - SIGKILL of the wrapper after saving the input, giving an incomplete case with no retry.
  - Write failures: disk full or permission denied.
- **Privacy:** seed canaries in event values, the command, paths and handler output, then check that none appear in the report or in status. Check modes are 0700 and 0600 and the owner is correct.
- **Install:** after a clean install, `hooks` works from the project directory, and a wrapper launched with `env -i` (no PATH) still runs.
- **Overhead:** measure child-start overhead and a near-limit input on a cold process, and record the numbers.

## Planned live checks

Use unmodified Droid 1.27.0, `live-demo/`, an installed `hooks` command, and tuistory to drive the terminal.
1. **Capture and replay**
   - Arm with `hooks capture` and Enter.
   - Confirm the marker row in `/hooks` → Effective, with no duplicate.
   - Send one prompt that reads `first.txt` then `second.txt` back to back.
   - The handler's audit should show one call per read. The case should hold one event whose length and SHA-256 match the first read.
   - Both native hook errors appear and the turn completes.
   - `cmp` and the mode match the original, and Effective shows the original command again.
   - Show the `hooks report` output.
   - With Droid idle, `replay --original` gives the TypeError and exit 1. `replay -- python3 fixed.py` gives exit 0 and the first fixture's inventory value. `event.json` is unchanged afterward.
2. **Cancel before capture**
   - Arm a fresh case, then cancel it (Ctrl+C or `hooks cancel`).
   - `cmp` and the mode match, and Effective shows the original command.
   - Trigger one read. The audit shows the original handler ran once, and the case has no event and no result.

Also check criterion 1's prompt text, decline with N without changing the file, and try one ambiguous configuration that should be refused. If a live step is blocked (for example, the marker is truncated or tuistory can't drive the terminal), record the blocker and report the automated result separately.

## Planned release artifacts
- `evidence/v1/EVIDENCE.md` with rows for criteria 1 to 8: test, observed result, and pass/fail, with live and automated results labeled.
- The overhead numbers.
- `hooks-cli/README.md` with the install command and exact rehearsal commands for both demo scenarios.
- Raw captures and audits stay local and are never added to shareable files.