# Verify a Hooks Replay demo

Check that the demo keeps the original hook behavior, saves only the first input, and restores the project configuration. The checks use the demo handler's audit and the two fixture files, not just what `hooks` reports.

## Check the capture and restoration

Start a fresh trial and follow the [quickstart through the restoration check in Droid](quickstart.md#6-droid-check-that-both-original-commands-are-back). Stop before the replays. The first command below assumes Helper is still in the disposable project and `trial` and `HOOK_REPLAY_HOME` are set by setup.

In **Helper**, check the configuration bytes and permissions:

```sh
cmp "$trial/before.json" .factory/hooks.json &&
  test "$(stat -f '%Lp' "$trial/before.json")" = "$(stat -f '%Lp' .factory/hooks.json)" &&
  printf '%s\n' 'Original configuration bytes and permissions match.'
```

Find the case and compare its capture to the original handler's audit:

```sh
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

If an assertion fails after you've already run the original replay, start a fresh trial. That replay appends a third audit entry.

## Check both replays and the report

Keep Droid idle. Run `hooks report` in **Helper** and check **Runs saved: 1** and **Original result: Failed (exit 1)**. To check JSON output, compare the redirected report with explicit `--json`:

```sh
hooks report > "$trial/report.json" &&
  hooks report --json > "$trial/report-explicit.json" &&
  cmp "$trial/report.json" "$trial/report-explicit.json" &&
  python3 - "$trial/report.json" <<'PY'
import json, pathlib, sys

report = json.loads(pathlib.Path(sys.argv[1]).read_text())
assert set(report) == {
    "event", "tool", "droid_version", "invocations", "exit_status", "read_response_type"
}
assert (report["event"], report["tool"]) == ("PostToolUse", "Read")
assert (report["invocations"], report["exit_status"], report["read_response_type"]) == (1, 1, "str")
assert "unconfirmed" in report["droid_version"]
print("Both JSON reports describe the first live hook run.")
PY
```

In place of the quickstart's two replay commands, run this block once. The original replay should show the `TypeError` and terminal outcome message. The replacement redirects stdout, so you should see no replay announcement or outcome line for it. Both commands should keep the saved input unchanged.

```sh
shasum -a 256 "$case_dir/event.json" > "$trial/event-before.sha256"
original_status=0
hooks replay --original || original_status=$?
fixed_status=0
hooks replay -- python3 fixed.py > "$trial/fixed-output.json" || fixed_status=$?
test "$original_status" -eq 1 && test "$fixed_status" -eq 0 &&
  printf '%s\n' 'Original replay exited 1. Replacement replay exited 0.'
```

Check that the fixed command used the first fixture, that the original replay received the first run's input, and that neither replay changed the saved bytes:

```sh
python3 - "$trial/fixed-output.json" <<'PY' &&
import json, pathlib, sys

expected = pathlib.Path("first.txt").read_text().strip().split("=", 1)[1]
assert json.loads(pathlib.Path(sys.argv[1]).read_text()) == {
    "systemMessage": f"DEMO: processed inventory={expected}"
}
audit = [json.loads(line) for line in pathlib.Path("audit.jsonl").read_text().splitlines()]
assert [record["fixture"] for record in audit] == ["first.txt", "second.txt", "first.txt"]
assert (audit[2]["bytes"], audit[2]["sha256"]) == (audit[0]["bytes"], audit[0]["sha256"])
print("Both replays used the first Read's input.")
PY
  shasum -a 256 -c "$trial/event-before.sha256"
```

Expect `Both replays used the first Read's input.` followed by a line ending in `event.json: OK`. If the Python checks fail, the checksum check doesn't run.

## Cancel before the first Read

1. **Helper:** Exit the previous Droid session. Return Helper to the repository root and run:

   ```sh
   source live-demo/setup.sh --cancel
   ```

   Copy the one-Read **Test prompt** now. This is a fresh trial.

2. **Droid:** Paste the printed launch command. Verify the disposable project path before trusting the folder if prompted.
3. **Helper:** Run `hooks capture`, choose `1`, and press Enter to confirm.
4. **Droid:** Confirm that only the selected hook has the marker in `/hooks` → **Effective**. Press Esc. Don't send the prompt yet.
5. **Helper:** Press Ctrl+C. Expect `Cancelled before saving any hook input.` and `Original project hook configuration restored on disk.` Check restoration and confirm there's no saved input or result:

   ```sh
   hooks status
   case_dir="$(find "$HOOK_REPLAY_HOME" -type f -name case.json -exec dirname {} \;)"
   cmp "$trial/before.json" .factory/hooks.json &&
     test "$(stat -f '%Lp' "$trial/before.json")" = "$(stat -f '%Lp' .factory/hooks.json)" &&
     test -f "$case_dir/case.json" &&
     test ! -e "$case_dir/event.json" && test ! -e "$case_dir/result.json" &&
     printf '%s\n' 'Configuration restored. No input or result saved.'
   ```

6. **Droid:** Reopen **Effective** and verify that both original commands are back with no marker. Press Esc and send the copied prompt. Expect one original hook failure and `CANCEL_CHECK_DONE`.
7. **Helper:** Verify that the failing hook ran once and the case still has no input or result:

   ```sh
   python3 - "$case_dir" <<'PY'
   import json, pathlib, sys

   audit = [json.loads(line) for line in pathlib.Path("audit.jsonl").read_text().splitlines()]
   assert [record["fixture"] for record in audit] == ["first.txt"]
   case = pathlib.Path(sys.argv[1])
   assert (case / "case.json").is_file()
   assert not (case / "event.json").exists()
   assert not (case / "result.json").exists()
   print("The hook ran once after cancellation. The case is still empty.")
   PY
   ```

## Clean up

Exit Droid or confirm it reloaded the original commands. In Helper, run `hooks status` to find the case name, then run `hooks delete` followed by that name. Setup doesn't remove the temporary directory or its CLI installation. Keep its audit and output files private. Open a fresh terminal to return to your usual `PATH`.
