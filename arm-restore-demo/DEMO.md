# Rehearse the original Hooks Replay prototype

This historical walkthrough tests whether a standalone helper could temporarily replace one `PostToolUse/Read` command, save one input, and restore the project configuration. The test used macOS 26.3, Droid 1.27.0, and Python 3.13.3. For today's `hooks` CLI, use the [disposable quickstart](../docs/quickstart.md) instead.

## Before you begin

Use only the disposable project in this directory. You need Droid and the Python interpreter shown in the commands below, but no additional install or terminal test runner. The original hook deliberately exits `1` when it sees a Read result.

The commands, case names, and `.factory/.hook-replay/` storage below belong to the prototype. If you rehearse again, substitute fresh case names (such as `capture-live` and `cancel-live`) consistently. Keep captures and any files under the local `private/` directory private.

## 1. Capture one invocation in a running session

In terminal A, start Droid from this project:

```sh
droid
```

To see the failure before capture, ask Droid: `Use Read exactly once on before-arm.txt. Do not use any other inner tool. Reply only BASELINE_DONE.` The test used the fixture's absolute path. Ctrl+O shows the original hook's exit `1` and `TypeError`. Press Ctrl+O again before checking reload notices.

In terminal B, also from this project:

```sh
/opt/homebrew/bin/python3 hook_replay.py list
/opt/homebrew/bin/python3 hook_replay.py arm PostToolUse/Read capture-run
```

Expect `Armed PostToolUse/Read (case capture-run)`. In Droid, open `/hooks` → **Effective** and check that the wrapped command is visible before triggering a Read. Close the view, then print the prompt in terminal B and paste it into terminal A:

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

Expect `captured; configuration restored` and `original config matches`. The report describes one invocation with exit `1` and response type `str`. It includes the event, tool, and Droid version, but not raw values or paths.

The corrected parser emits `{"systemMessage": "DEMO: processed inventory=FIRST_REPLAY_DUMMY"}` without another Droid turn. In the test, the handler audit and Droid transcript showed one call per fixture. Only the first input was saved.

## 3. Cancel without an event

In terminal B, arm a separate case, then cancel without running a tool in Droid between the two commands:

```sh
/opt/homebrew/bin/python3 hook_replay.py arm PostToolUse/Read cancel-run
/opt/homebrew/bin/python3 hook_replay.py cancel cancel-run
/opt/homebrew/bin/python3 hook_replay.py report cancel-run
/usr/bin/cmp -s .factory/.hook-replay/cancel-run/original.json .factory/hooks.json && printf 'original config matches\n'
```

In the test, `/hooks` → **Effective** showed the wrapper after arming and the original command after cancellation. Expect `cancelled; configuration restored`, `no event captured`, and `original config matches`. To check that the next Read isn't captured, print this prompt and send it to Droid:

```sh
printf 'Use Read exactly once on %s/after-cancel.txt. Do not use any other inner tool. Reply only CANCEL_CHECK_DONE.\n' "$PWD"
```

Expect one original hook failure and `CANCEL_CHECK_DONE`. The cancelled case still has no capture. The prototype restores the file but leaves its local case directory and helper in place. Remove them only when no wrapper is still in use and you no longer need the files.

## Evidence and limits

The second Read started 199 ms after the first hook start. Droid still used the cached wrapper, which ran the original command without saving another input. Capture and cancellation restored the original bytes and mode (`0644`).

The original test notes (`private/pair-check.txt` and `private/cancel-check.txt`), transcripts, captures, and audits stayed local. The prototype test didn't cover customer installation, other config sources, process-crash recovery, or concurrent config edits.
