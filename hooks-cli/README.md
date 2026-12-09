# Hooks Replay v1

Save the input from the next run of one editable `PostToolUse/Read` hook, then replay it locally without another Droid turn. The saved input is the **capture**. A **case** is the local record identified by its case name. Hooks Replay runs on macOS and Python 3.11 or newer and was tested with Droid 1.27.0. It temporarily edits the project hook configuration and does not modify Droid.

## Install

From the repository root, with `~/.local/bin` on `PATH`:

```sh
python3 -m venv ~/.local/share/hook-replay/venv && ~/.local/share/hook-replay/venv/bin/pip install ./hooks-cli && mkdir -p ~/.local/bin && ln -s ~/.local/share/hook-replay/venv/bin/hooks ~/.local/bin/hooks
```

The venv avoids writing into Homebrew's externally managed Python. `hooks --help` checks the install. Do not move or remove the venv until affected Droid sessions have reloaded the original project hook configuration or exited.

## Capture and replay

1. Keep only one active Droid session using this project, or pause matching activity in every other session. Pause configuration edits and sync as well.
2. In a second terminal at the same working directory as Droid, run `hooks capture`. Compare the displayed original hook command with `/hooks` → **Effective** and press Enter or Y. Press N or send EOF to decline without changing the configuration.
3. When the helper says **Project hook configuration updated.**, the change is on disk, not necessarily loaded in Droid. In Droid, reopen `/hooks` and select **Effective**. Confirm the expected `PostToolUse/Read` row starts with `: hr-<marker>;` and there is no duplicate. Press Ctrl+C in the helper terminal to cancel if you cannot confirm it. Close the view before the next Read.
4. Run the desired Read in Droid. The helper saves one input, tries to restore the configuration, and runs the original hook command with the same input. Later runs do not save input. A different session using the same configuration can use up the case first.
5. Use the case name with the commands below. You can omit `[case]` if this project has exactly one case.

| Command | What it does |
| --- | --- |
| `hooks status [case]` | Shows whether input was saved and whether the configuration was restored on disk. |
| `hooks report [case]` | Shows six shareable fields after a complete result. The version is the helper's `droid --version`, unconfirmed for the running session. |
| `hooks replay [case] --original` | Feeds the saved input to the original hook command in its recorded working directory. |
| `hooks replay [case] -- python3 fixed.py` | Replays to the explicit program and arguments, without an extra shell. |
| `hooks cancel [case]` | Cancels before the hook run starts for this case. Ctrl+C in the waiting terminal also cancels. |
| `hooks recover [case]` | Checks and retries configuration restoration after an interruption. The helper also checks for interrupted cases on startup. |
| `hooks delete <case>` | Deletes a local case once it is no longer outstanding and restoration is resolved. |

The report's `invocations` field counts captured runs, not all hook runs. In the demo, the hook runs twice and `invocations` is `1`.

Replay uses your current environment. Run only trusted commands, and use an isolated target if a command has side effects. Above 8 MiB of serialized input, the helper forwards the full input where possible but does not save it. A case without a recorded hook result cannot be reported or replayed. If the helper terminal closes unexpectedly, run `hooks cancel` before continuing if you no longer want to save the next input.

The private store defaults to `~/Library/Application Support/hook-replay/<project-id>/<case>/`, outside the checkout. `HOOK_REPLAY_HOME` can set an absolute, owner-only base directory outside the checkout. The project ID is the SHA-256 of the absolute canonical `.factory/hooks.json` path. Keep `event.json`, config snapshots, local outputs and audits private. Share only the reviewed `hooks report` output.

When the helper says **Original project hook configuration restored on disk.**, the original bytes and permissions are back. Reopen **Effective** to verify Droid reloaded them. If the helper says it could not restore automatically, review the current file and the original and temporary configuration snapshots in the case directory. Keep a separate copy of any changes before putting back the original configuration. Run `hooks recover` to confirm restoration before reapplying those changes. The helper does not retry the original hook command.

## Technical notes: supported hook configuration

The [public Droid hooks documentation](https://docs.factory.com/harness/hooks) describes project, folder and user configuration, plus org, runtime `--settings` and plugin sources. The helper selects the hook in the working directory's `.factory/hooks.json`. It checks readable `settings.local.json` and `settings.json` hook maps, standalone `hooks.json`, and the legacy `hooks/hooks.json` when the standalone file is absent. It checks known project and user files, including ancestor `.factory` directories through the Git root for a nested workspace. It refuses competing Read commands even when Droid might deduplicate or override a copy. The helper does not resolve session-only settings, managed configs or plugin hooks. Check Effective for those sources.

`*`, omitted and empty matchers match broadly. The docs also describe exact-name lists separated by `|` or `,` and JavaScript regex matchers. The helper counts commands in lists and broad matches, refuses unclassified regexes, and only arms a single command under literal `Read`. JSONC, ambiguous input, unsafe config metadata and configs that change after consent are refused without replacing the config.

## Known limitations

If the helper can’t acquire the project lock in time, the original hook still runs and capture stays armed, so a later read may be saved.

## Rehearse capture and offline replay

Use exactly two terminals: **Helper** for shell commands and **Droid** for the Droid session. Start with a fresh copy outside the Git checkout so Droid loads `.factory/hooks.json` in the **Project** scope.

**1. Helper:** From the repository root, create the demo project and print the Droid prompt. Copy the prompt now, before `hooks capture` takes over this terminal.

```sh
trial="$(mktemp -d "${TMPDIR:-/tmp}/hooks-capture.XXXXXXXX")"
trial="$(cd "$trial" && pwd -P)"
cp -R live-demo "$trial/project"
cd "$trial/project"
export HOOK_REPLAY_HOME="$trial/cases"
test ! -e audit.jsonl
cp -p .factory/hooks.json "$trial/before.json"
printf 'Droid working directory: %s\n' "$PWD"
printf 'In one Script call, await tools.Read for %s/first.txt, then immediately await tools.Read for %s/second.txt. Do not retry or call any other inner tool. Reply only PAIR_DONE.\n' "$PWD" "$PWD"
```

**2. Droid:** `cd` to the printed directory and run `droid`. If Droid asks whether to trust the disposable demo folder, check the displayed path and choose **Trust this folder**. Open `/hooks` → **Effective**, check for the original `python3 handler.py` row, and close the view.

**3. Helper:** Run `hooks capture` and press Enter. This terminal waits until the input and result are saved, or you cancel.

```sh
hooks capture
```

**4. Droid:** Reopen `/hooks` → **Effective** to check for the single marked row. Close it, then paste and send the prompt you copied in step 1. Expect two TypeErrors (Ctrl+O opens the details) and `PAIR_DONE`. After the helper reports restoration, reopen **Effective** and check that `python3 handler.py` is back.

**5. Helper:** Wait for the Helper shell prompt to return. On success, expect these final lines:

```text
Saved input from one hook run.
Original project hook configuration restored on disk.
Capture complete. Ready to report or replay.
```

If the hook result is still pending when the first line appears, that line reads `Saved input from one hook run. Waiting for the hook result.`

At the shell prompt, verify the configuration, show the report, and compare the capture with the first Read:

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
print("The original hook command ran twice. The capture matches the first run only.")
PY
```

**6. Helper:** Leave Droid idle and replay both commands. The original hook command also adds an audit row during replay, so do the two-read audit check first.

```sh
shasum -a 256 "$case_dir/event.json" > "$trial/event-before.sha256"
original_status=0
hooks replay --original || original_status=$?
printf 'Original replay exit: %s\n' "$original_status"
test "$original_status" -eq 1
hooks replay -- python3 fixed.py > "$trial/fixed-output.json"
fixed_status=$?
printf 'Corrected replay exit: %s\n' "$fixed_status"
test "$fixed_status" -eq 0
python3 - "$trial/fixed-output.json" <<'PY'
import json, pathlib, sys
expected = pathlib.Path("first.txt").read_text().strip().split("=", 1)[1]
assert json.loads(pathlib.Path(sys.argv[1]).read_text()) == {
    "systemMessage": f"DEMO: processed inventory={expected}"
}
PY
cat "$trial/fixed-output.json"
shasum -a 256 -c "$trial/event-before.sha256"
```

The original replay prints the same TypeError. The corrected replay reports `FIRST_REPLAY_DUMMY`. After you are finished with the case, run `hooks delete "$(basename "$case_dir")"`. Keep any rehearsal audits private.

## Rehearse cancellation before a Read

Reuse the same two terminals. Exit the previous Droid session. **1. Helper:** Return to the repository root, make a fresh copy, and copy the printed prompt before starting `hooks capture`.

```sh
trial="$(mktemp -d "${TMPDIR:-/tmp}/hooks-cancel.XXXXXXXX")"
trial="$(cd "$trial" && pwd -P)"
cp -R live-demo "$trial/project"
cd "$trial/project"
export HOOK_REPLAY_HOME="$trial/cases"
test ! -e audit.jsonl
cp -p .factory/hooks.json "$trial/before.json"
printf 'Droid working directory: %s\n' "$PWD"
printf 'Use Read exactly once on %s/first.txt. Do not use any other inner tool. Reply only CANCEL_CHECK_DONE.\n' "$PWD"
```

**2. Droid:** `cd` to the printed directory and run `droid`. If Droid asks whether to trust the disposable demo folder, check the displayed path and choose **Trust this folder**.

**3. Helper:** Run `hooks capture` and press Enter. **Droid:** Confirm the marked row in `/hooks` → **Effective**, but do not run a tool.

**4. Helper:** Press Ctrl+C. At the shell prompt, check that no input was saved and the original configuration is back:

```sh
hooks status
cmp "$trial/before.json" .factory/hooks.json
test "$(stat -f '%Lp' "$trial/before.json")" = "$(stat -f '%Lp' .factory/hooks.json)"
case_dir="$(find "$HOOK_REPLAY_HOME" -type f -name case.json -exec dirname {} \;)"
test ! -e "$case_dir/event.json" && test ! -e "$case_dir/result.json"
```

Expect `Cancelled before saving any hook input.` and `Original project hook configuration restored on disk.`

**5. Droid:** Reopen **Effective** to check that only `python3 handler.py` remains. Close the view and send the prompt you copied in step 1. Expect one original failure and `CANCEL_CHECK_DONE`.

**6. Helper:** Check that the original hook command ran once, with no saved input or result:

```sh
python3 - <<'PY'
import json, pathlib
audit = [json.loads(line) for line in pathlib.Path("audit.jsonl").read_text().splitlines()]
assert [record["fixture"] for record in audit] == ["first.txt"]
PY
test ! -e "$case_dir/event.json" && test ! -e "$case_dir/result.json"
hooks delete "$(basename "$case_dir")"
```
