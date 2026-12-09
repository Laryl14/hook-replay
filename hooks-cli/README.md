# Hooks Replay v1

Capture the next `PostToolUse/Read` invocation of one editable Droid command hook, then replay the exact input locally without another Droid turn. This is a standalone CLI for macOS and Python 3.11 or newer, tested with Droid 1.27.0. It temporarily edits project hook config and does not modify Droid.

## Install

From the repository root, with `~/.local/bin` on `PATH`:

```sh
python3 -m venv ~/.local/share/hook-replay/venv && ~/.local/share/hook-replay/venv/bin/pip install ./hooks-cli && mkdir -p ~/.local/bin && ln -s ~/.local/share/hook-replay/venv/bin/hooks ~/.local/bin/hooks
```

The venv avoids writing into Homebrew's externally managed Python. `hooks --help` checks the install. The installed wrapper uses absolute interpreter and module paths. Do not move or remove the venv until sessions using the wrapper have reloaded or exited.

## Capture and replay

1. Keep only one active Droid session using this project, or pause matching activity in every other session. Pause config edits and sync during the capture.
2. In a second terminal at the same working directory as Droid, run `hooks capture`. Check the displayed command against the original row in `/hooks` → **Effective** and press Enter or Y. N or EOF declines without arming.
3. **Installed on disk** does not mean loaded in Droid. Open or reopen `/hooks` and select **Effective**. Confirm the expected `PostToolUse/Read` row starts with the printed `: hr-<marker>;` and there is no duplicate. Cancel if you cannot confirm it. Close the view before triggering Read.
4. Run the desired Read in Droid. The first eligible wrapper to claim the case saves the bytes, attempts to restore the config, and forwards stdin and the original handler's output and exit status. Later invocations run the original without capturing. A different session using the same file can claim it first.
5. Use the generated name with the commands below. You can omit `[case]` if this project has exactly one case.

| Command | What it does |
| --- | --- |
| `hooks status [case]` | Shows capture and on-disk restore states separately. |
| `hooks report [case]` | Shows six shareable fields after a complete result. The version is the helper's `droid --version`, unconfirmed for the running session. |
| `hooks replay [case] --original` | Replays the immutable input to the saved shell command from the recorded working directory. |
| `hooks replay [case] -- python3 fixed.py` | Replays to the explicit program and arguments, without an extra shell. |
| `hooks cancel [case]` | Cancels before a wrapper claims the case. Ctrl+C in the waiting terminal also cancels. |
| `hooks recover [case]` | Reconciles an interrupted arm or restore. Each helper command also checks the local journal at startup. |
| `hooks delete <case>` | Deletes a local case once it is no longer outstanding and restoration is resolved. |

Replay uses your current environment. Run only trusted commands, and use an isolated target if a handler has side effects. For serialized input above 8 MiB, the wrapper forwards the full input where possible but saves no event and marks the case incomplete. An interrupted handler with no recorded outcome cannot be reported or replayed. An interrupted foreground wait may leave the config armed; run `hooks cancel` before continuing if you no longer want it to capture.

The private store defaults to `~/Library/Application Support/hook-replay/<project-id>/<case>/`, outside the checkout. `HOOK_REPLAY_HOME` can set an absolute, owner-only base directory outside the checkout. The project ID is the SHA-256 of the absolute canonical `.factory/hooks.json` path. Keep `event.json`, config snapshots, local outputs and audits private. Share only the reviewed `hooks report` output.

`Restore: restored` means the original bytes and mode are on disk. Reopen **Effective** to verify reload. If you see `needs_recovery`, the helper kept the edited file and both snapshots. Reconcile the file yourself rather than replacing another person's edits. Then run `hooks recover`. The helper does not retry the original live handler.

## Supported hook config

The [public Droid hooks documentation](https://docs.factory.com/harness/hooks) describes project, folder and user configuration, plus org, runtime `--settings` and plugin sources. The helper selects the hook in the working directory's `.factory/hooks.json`. It checks readable `settings.local.json` and `settings.json` hook maps, standalone `hooks.json`, and the legacy `hooks/hooks.json` when the standalone file is absent. It checks known project and user files, including ancestor `.factory` directories through the Git root for a nested workspace. It refuses competing Read commands even when Droid might deduplicate or override a copy. The helper does not resolve session-only settings, managed configs or plugin hooks. Check Effective for those sources.

`*`, omitted and empty matchers match broadly. The docs also describe exact-name lists separated by `|` or `,` and JavaScript regex matchers. The helper counts commands in lists and broad matches, refuses unclassified regexes, and only arms a single command under literal `Read`. JSONC, ambiguous input, unsafe config metadata and configs that change after consent are refused without replacing the config.

## Known limitations

If the helper can’t acquire the project lock in time, the original hook still runs and capture stays armed, so a later read may be saved.

## Rehearse capture and offline replay

Use a new copy outside the Git checkout so Droid loads `.factory/hooks.json` in the **Project** scope. From the repository root in the helper terminal:

```sh
trial="$(mktemp -d "${TMPDIR:-/tmp}/hooks-capture.XXXXXXXX")"
trial="$(cd "$trial" && pwd -P)"
cp -R live-demo "$trial/project"
cd "$trial/project"
export HOOK_REPLAY_HOME="$trial/cases"
test ! -e audit.jsonl
cp -p .factory/hooks.json "$trial/before.json"
printf 'Droid working directory: %s\n' "$PWD"
```

In a second terminal, `cd` to the printed directory and run `droid`. In the helper terminal run `hooks capture` and press Enter. Confirm the single marked row in `/hooks` → **Effective**, then close it. Print and paste this prompt into Droid:

```sh
printf 'In one Script call, await tools.Read for %s/first.txt, then immediately await tools.Read for %s/second.txt. Do not retry or call any other inner tool. Reply only PAIR_DONE.\n' "$PWD" "$PWD"
```

Expect both native TypeErrors and `PAIR_DONE`. Reopen **Effective** and check that `python3 handler.py` is back. In the helper terminal, once capture finishes:

```sh
cmp "$trial/before.json" .factory/hooks.json
test "$(stat -f '%Lp' "$trial/before.json")" = "$(stat -f '%Lp' .factory/hooks.json)"
hooks status
hooks report
case_dir="$(find "$HOOK_REPLAY_HOME" -type f -name case.json -exec dirname {} \;)"
python3 - "$case_dir/event.json" <<'PY'
import hashlib, json, pathlib, sys
audit = [json.loads(line) for line in pathlib.Path("audit.jsonl").read_text().splitlines()]
assert [record["fixture"] for record in audit] == ["first.txt", "second.txt"]
event = pathlib.Path(sys.argv[1]).read_bytes()
assert len(event) == audit[0]["bytes"]
assert hashlib.sha256(event).hexdigest() == audit[0]["sha256"]
print("Two handler invocations. Saved input matches the first only.")
PY
```

With Droid idle, replay both handlers. The failing replay also adds an audit row, so do the two-read audit check first.

```sh
shasum -a 256 "$case_dir/event.json" > "$trial/event-before.sha256"
original_status=0
hooks replay --original || original_status=$?
test "$original_status" -eq 1
hooks replay -- python3 fixed.py > "$trial/fixed-output.json"
fixed_status=$?
test "$fixed_status" -eq 0
python3 - "$trial/fixed-output.json" <<'PY'
import json, pathlib, sys
expected = pathlib.Path("first.txt").read_text().strip().split("=", 1)[1]
assert json.loads(pathlib.Path(sys.argv[1]).read_text()) == {
    "systemMessage": f"DEMO: processed inventory={expected}"
}
PY
shasum -a 256 -c "$trial/event-before.sha256"
```

The original replay prints the same TypeError. The corrected replay reports `FIRST_REPLAY_DUMMY`. After you are finished with the case, run `hooks delete "$(basename "$case_dir")"`. Keep any rehearsal audits private.

## Rehearse cancellation before a Read

Exit the previous Droid session. In a helper terminal at the repository root:

```sh
trial="$(mktemp -d "${TMPDIR:-/tmp}/hooks-cancel.XXXXXXXX")"
trial="$(cd "$trial" && pwd -P)"
cp -R live-demo "$trial/project"
cd "$trial/project"
export HOOK_REPLAY_HOME="$trial/cases"
test ! -e audit.jsonl
cp -p .factory/hooks.json "$trial/before.json"
printf 'Droid working directory: %s\n' "$PWD"
```

In a second terminal, `cd` to the printed directory and run `droid`. Run `hooks capture` in the helper terminal and press Enter. Confirm the marked row in `/hooks` → **Effective**, but do not run a tool. Press Ctrl+C in the helper terminal, then run:

```sh
hooks status
cmp "$trial/before.json" .factory/hooks.json
test "$(stat -f '%Lp' "$trial/before.json")" = "$(stat -f '%Lp' .factory/hooks.json)"
case_dir="$(find "$HOOK_REPLAY_HOME" -type f -name case.json -exec dirname {} \;)"
test ! -e "$case_dir/event.json" && test ! -e "$case_dir/result.json"
printf 'Use Read exactly once on %s/first.txt. Do not use any other inner tool. Reply only CANCEL_CHECK_DONE.\n' "$PWD"
```

Expect `Capture: cancelled` and `Restore: restored`. Reopen **Effective** to check that only `python3 handler.py` remains. Close the view and send the printed prompt. Check for one original failure, `CANCEL_CHECK_DONE`, and no saved input or result:

```sh
python3 - <<'PY'
import json, pathlib
audit = [json.loads(line) for line in pathlib.Path("audit.jsonl").read_text().splitlines()]
assert [record["fixture"] for record in audit] == ["first.txt"]
PY
test ! -e "$case_dir/event.json" && test ! -e "$case_dir/result.json"
hooks delete "$(basename "$case_dir")"
```
