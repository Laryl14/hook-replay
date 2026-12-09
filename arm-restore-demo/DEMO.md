# Hook Replay: select, capture, and restore

Technical feasibility on macOS 26.3, Droid 1.27.0, Python 3.13.3. This is a local probe for one editable `PostToolUse/Read` command in project `.factory/hooks.json`. The probe temporarily changes the command, then restores the original file. It is not a new `/hooks` action.

Use this disposable project only. The original hook deliberately exits 1 when it sees a Read result. No additional install is needed beyond the existing Droid CLI and Python 3; the helper and fixtures are in this folder. The terminal test runner is not required. The case names below were used in the actual test. On this tested checkout, use fresh case names (such as `capture-live` and `cancel-live`) consistently if rehearsing again. Keep raw captures and all files under `private/` local.

## 1. Capture one invocation in a running session

In terminal A, from this project:

```sh
droid
```

Optional: establish the failure before capture. Ask Droid: `Use Read exactly once on before-arm.txt. Do not use any other inner tool. Reply only BASELINE_DONE.` In the test this prompt used the absolute fixture path. Ctrl+O shows the original hook's exit 1 and TypeError. Return to the normal view with Ctrl+O before checking reload notices.

In terminal B, also from this project:

```sh
/opt/homebrew/bin/python3 hook_replay.py list
/opt/homebrew/bin/python3 hook_replay.py arm PostToolUse/Read capture-run
```

Expect `Armed PostToolUse/Read (case capture-run)`. In Droid, `/hooks` → **Effective** shows the wrapped project command once reloaded; close it before submitting the prompt. Print the exact prompt in terminal B and paste it into terminal A:

```sh
printf 'In one Script call, await tools.Read for %s/first.txt, then immediately await tools.Read for %s/second.txt. Do not retry or call any other inner tool. Reply only PAIR_DONE.\n' "$PWD" "$PWD"
```

Expect two hook failures, then `PAIR_DONE`. The original handler still has its staged bug, and still runs once per read.

## 2. Check restoration, review the report, and replay

In terminal B:

```sh
/opt/homebrew/bin/python3 hook_replay.py status capture-run
/usr/bin/cmp -s .factory/.hook-replay/capture-run/original.json .factory/hooks.json && printf 'original config matches\n'
/opt/homebrew/bin/python3 hook_replay.py report capture-run
/opt/homebrew/bin/python3 hook_replay.py replay capture-run /opt/homebrew/bin/python3 fixed.py
```

Expect `captured; configuration restored` and `original config matches`. The report contains the event, tool, Droid version, one invocation, exit 1, and response type `str`, with no raw values or paths. The corrected parser emits `{"systemMessage": "DEMO: processed inventory=FIRST_REPLAY_DUMMY"}`, with no Droid turn. The independent live audit and native transcript verified one handler call each for `first.txt` and `second.txt`, and only one saved input (the first).

## 3. Cancel without an event

```sh
/opt/homebrew/bin/python3 hook_replay.py arm PostToolUse/Read cancel-run
/opt/homebrew/bin/python3 hook_replay.py cancel cancel-run
/opt/homebrew/bin/python3 hook_replay.py report cancel-run
/usr/bin/cmp -s .factory/.hook-replay/cancel-run/original.json .factory/hooks.json && printf 'original config matches\n'
```

In the test, we opened `/hooks` → **Effective** after arming and again after cancelling, and did not run a tool between arm and cancel. Expect `cancelled; configuration restored`, `no event captured`, and `original config matches`. To verify the next read is not captured, print the exact prompt and send it to Droid:

```sh
printf 'Use Read exactly once on %s/after-cancel.txt. Do not use any other inner tool. Reply only CANCEL_CHECK_DONE.\n' "$PWD"
```

Expect one failure from the original handler and `CANCEL_CHECK_DONE`; the cancelled case still has no capture. The probe restores the config automatically, but does not delete its private case directory or uninstall itself. When no wrapper is in flight and its files are no longer needed, clean up the cases and helper as you would a local capture.

## Evidence and limits

`private/pair-check.txt` and `private/cancel-check.txt` summarize the checks. The second Read started 199 ms after the first hook start, still invoked Droid's cached wrapper, and passed through without an extra capture. Both restoration paths returned the original config bytes and mode (0644). Do not share raw captures, transcripts, or audits. We did not test installation by a customer, other config sources, process-crash recovery, or a concurrent config edit.
