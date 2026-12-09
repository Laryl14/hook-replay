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
3. When the helper says **Project hook configuration updated.**, the change is on disk, not necessarily loaded in Droid. In Droid, open `/hooks` and press Tab until **Effective**. Confirm the expected `PostToolUse/Read` row starts with `: hr-<marker>;` and there is no duplicate. Press Ctrl+C in the helper terminal to cancel if you cannot confirm it. Press Esc to close the view before the next Read.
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

Replay uses your current environment. Run only trusted commands, and use an isolated target if a command has side effects. When both output streams are terminals, replay prints one result line to stderr after the command runs. Piping or redirecting either stream suppresses the line without changing the command's output or exit status. Above 8 MiB of serialized input, the helper forwards the full input where possible but does not save it. A case without a recorded hook result cannot be reported or replayed. If the helper terminal closes unexpectedly, run `hooks cancel` before continuing if you no longer want to save the next input.

The private store defaults to `~/Library/Application Support/hook-replay/<project-id>/<case>/`, outside the checkout. `HOOK_REPLAY_HOME` can set an absolute, owner-only base directory outside the checkout. The project ID is the SHA-256 of the absolute canonical `.factory/hooks.json` path. Keep `event.json`, config snapshots, local outputs and audits private. Share only the reviewed `hooks report` output.

When the helper says **Original project hook configuration restored on disk.**, the original bytes and permissions are back. Reopen **Effective** to verify Droid reloaded them. If the helper says it could not restore automatically, review the current file and the original and temporary configuration snapshots in the case directory. Keep a separate copy of any changes before putting back the original configuration. Run `hooks recover` to confirm restoration before reapplying those changes. The helper does not retry the original hook command.

## Technical notes: supported hook configuration

The [public Droid hooks documentation](https://docs.factory.com/harness/hooks) describes project, folder and user configuration, plus org, runtime `--settings` and plugin sources. The helper selects the hook in the working directory's `.factory/hooks.json`. It checks readable `settings.local.json` and `settings.json` hook maps, standalone `hooks.json`, and the legacy `hooks/hooks.json` when the standalone file is absent. It checks known project and user files, including ancestor `.factory` directories through the Git root for a nested workspace. It refuses competing Read commands even when Droid might deduplicate or override a copy. The helper does not resolve session-only settings, managed configs or plugin hooks. Check Effective for those sources.

`*`, omitted and empty matchers match broadly. The docs also describe exact-name lists separated by `|` or `,` and JavaScript regex matchers. The helper counts commands in lists and broad matches, refuses unclassified regexes, and only arms a single command under literal `Read`. JSONC, ambiguous input, unsafe config metadata and configs that change after consent are refused without replacing the config.

## Known limitations

If the helper can’t acquire the project lock in time, the original hook still runs and capture stays armed, so a later read may be saved.

## Rehearse capture and offline replay

Use exactly two terminals: **Helper** for shell commands and **Droid** for the Droid session. Start with a fresh copy outside the Git checkout so Droid loads `.factory/hooks.json` in the **Project** scope.

**1. Helper:** From the repository root, source the setup script. Copy the printed Droid prompt now, before `hooks capture` takes over this terminal.

```sh
source live-demo/setup.sh
```

The script changes Helper's working directory to the disposable project. It exports `trial` (the disposable directory, with baseline `before.json`) and `HOOK_REPLAY_HOME` (the private case store next to the project).

**2. Droid:** Paste the printed launch block into this terminal's shell. If Droid asks whether to trust the disposable demo folder, check the displayed path and choose **Trust this folder**. Open `/hooks`, press Tab until **Effective**, and check for the original `python3 handler.py` row. Press Esc to close.

**3. Helper:** Run `hooks capture` and press Enter. This terminal waits until the input and result are saved, or you cancel.

```sh
hooks capture
```

**4. Droid:** Reopen `/hooks` and press Tab until **Effective** to check for the single marked row. If the marker is missing or duplicated, cancel in Helper instead of sending the prompt. Otherwise press Esc, then paste and send the prompt you copied in step 1. Expect two TypeErrors (Ctrl+O opens the details) and `PAIR_DONE`. After Helper reports restoration, reopen `/hooks`, Tab to **Effective**, and check that `python3 handler.py` is back. Press Esc to close.

**5. Helper:** Wait for the Helper shell prompt to return. On success, expect these final lines:

```text
Saved input from one hook run.
Original project hook configuration restored on disk.
Capture complete. Ready to report or replay.
```

If the hook result is still pending when the first line appears, that line reads `Saved input from one hook run. Waiting for the hook result.`

**6. Helper:** Leave Droid idle and enter these commands one at a time. The original replay shows the same TypeError and `Original replay failed (exit 1).` The replacement shows `FIRST_REPLAY_DUMMY` and `Replacement replay succeeded (exit 0).`

```sh
hooks report
hooks replay --original
hooks replay -- python3 fixed.py
```

## Rehearse cancellation before a Read

Reuse the same two terminals. Exit the previous Droid session.

**1. Helper:** Return to the repository root, create a fresh copy, and copy the printed one-Read prompt before starting capture.

```sh
source live-demo/setup.sh --cancel
```

**2. Droid:** Paste the printed launch block into its shell. If Droid asks whether to trust the disposable demo folder, check the displayed path and choose **Trust this folder**.

**3. Helper:** Run `hooks capture` and press Enter. In **Droid**, open `/hooks` and press Tab until **Effective** to check the marker. Press Esc to close, but do not send the prompt yet.

**4. Helper:** Press Ctrl+C. Expect `Cancelled before saving any hook input.` and `Original project hook configuration restored on disk.`

**5. Droid:** Reopen `/hooks`, press Tab until **Effective**, and check that only `python3 handler.py` remains. Press Esc and send the one-Read prompt. Expect one original failure and `CANCEL_CHECK_DONE`.

## Verification

These checks are separate from the on-screen flow. For a clean audit, use a fresh trial and run the capture checks after step 5, **before** the original replay appends another audit entry. Keep Droid idle for the replay checks.

### Capture, restoration and first Read

In **Helper**, check configuration bytes and permissions, then compare the saved input with the first hook run:

```sh
cmp "$trial/before.json" .factory/hooks.json
test "$(stat -f '%Lp' "$trial/before.json")" = "$(stat -f '%Lp' .factory/hooks.json)"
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

### Replay exit codes, output and saved input

Use these commands in place of the two bare replays. Check the exits, compare the replacement output with `first.txt`, and verify both replays left `event.json` unchanged. The original replay adds a third audit entry; it should match the first live Read's input.

```sh
shasum -a 256 "$case_dir/event.json" > "$trial/event-before.sha256"
original_status=0
hooks replay --original || original_status=$?
test "$original_status" -eq 1
fixed_status=0
hooks replay -- python3 fixed.py > "$trial/fixed-output.json" || fixed_status=$?
test "$fixed_status" -eq 0
python3 - "$trial/fixed-output.json" <<'PY'
import json, pathlib, sys
expected = pathlib.Path("first.txt").read_text().strip().split("=", 1)[1]
assert json.loads(pathlib.Path(sys.argv[1]).read_text()) == {
    "systemMessage": f"DEMO: processed inventory={expected}"
}
audit = [json.loads(line) for line in pathlib.Path("audit.jsonl").read_text().splitlines()]
assert [record["fixture"] for record in audit] == ["first.txt", "second.txt", "first.txt"]
assert (audit[2]["bytes"], audit[2]["sha256"]) == (audit[0]["bytes"], audit[0]["sha256"])
PY
cat "$trial/fixed-output.json"
shasum -a 256 -c "$trial/event-before.sha256"
```

### Cancellation

After cancelling in Helper, check that no input was saved and the original configuration is back:

```sh
hooks status
cmp "$trial/before.json" .factory/hooks.json
test "$(stat -f '%Lp' "$trial/before.json")" = "$(stat -f '%Lp' .factory/hooks.json)"
case_dir="$(find "$HOOK_REPLAY_HOME" -type f -name case.json -exec dirname {} \;)"
test ! -e "$case_dir/event.json" && test ! -e "$case_dir/result.json"
```

After Droid runs the one-Read prompt, check that the original hook command ran once and still no input or result was saved:

```sh
python3 - <<'PY'
import json, pathlib
audit = [json.loads(line) for line in pathlib.Path("audit.jsonl").read_text().splitlines()]
assert [record["fixture"] for record in audit] == ["first.txt"]
PY
test ! -e "$case_dir/event.json" && test ! -e "$case_dir/result.json"
```

### Cleanup

Exit Droid or confirm it has reloaded the original command. Run `hooks status` in Helper to find the case name, then `hooks delete <case>` when finished. The setup script does not remove the disposable directory. Keep its audit and output files private.
