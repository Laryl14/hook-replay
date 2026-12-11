# Reproduce a hook failure and test a fix

Use a disposable project to capture a failing Droid hook. Replay the original command to reproduce the failure, then run the fixed command on the same input. The fix should return `FIRST_REPLAY_DUMMY`, the value in the first file Droid reads.

## Before you begin

On macOS, have Git, Droid, and Python 3.11 or later on your `PATH`. Use two terminals: **Helper** (Bash or zsh) for setup and `hooks`, and **Droid** for the running session. You don't need to [install `hooks`](../hooks-cli/README.md#install) separately.

## 1. Helper: Set up the demo

From the repository root, run:

```sh
source live-demo/setup.sh
```

Setup prints `Hooks Replay demo ready`, moves Helper into a fresh project outside the checkout, and puts the demo's `hooks` first on Helper's `PATH`. It doesn't replace an existing install, but it might download Python build dependencies.

Copy the prompt under **Test prompt** now. You won't have a Helper shell prompt while `hooks capture` is waiting. Keep the printed Droid launch command handy too.

## 2. Droid: Open the project and check the hooks

Paste the printed launch command into the Droid terminal's shell. If prompted to trust a folder, check that it's the disposable project from setup before choosing **Trust this folder**.

Open `/hooks` and press Tab until **Effective** is selected. Check that `python3 handler.py` and `python3 quiet.py` both appear as Project hooks. Press Esc to close the view.

## 3. Helper: Set up capture for the failing hook

```sh
hooks capture
```

Choose `1` (`python3 handler.py`). When the confirmation asks to temporarily wrap that command, press Enter. `python3 quiet.py` keeps running normally.

Helper prints the case name, `Project hook configuration updated.`, and an `hr-` marker. The change is on disk, but Droid might not have loaded it yet.

## 4. Droid: Confirm the marker and run two Reads

Reopen `/hooks` → **Effective**. The selected hook's command should start with `: hr-<marker>;` using the marker printed by Helper. Only that hook should be marked, with no duplicate. `python3 quiet.py` should still be unmarked.

If you can't confirm the marker and the unmarked hook, press Ctrl+C in Helper and [troubleshoot the configuration](troubleshooting.md#the-marker-is-missing-or-duplicated). Don't send the prompt.

Once the hooks look right, press Esc and send the prompt from step 1. Expect two `TypeError` failures and `PAIR_DONE`. Press Ctrl+O to see hook details if they're collapsed.

## 5. Helper: Check the capture and restoration

Wait for the Helper shell prompt to return. On a completed capture, expect:

```text
Saved input from one hook run.
Original project hook configuration restored on disk.
Capture complete. Ready to report or replay.
```

The first line can say `Saved input from one hook run. Waiting for the hook result.` while the original command is still running. If capture or restoration doesn't finish, [check the case status](troubleshooting.md#check-the-case).

## 6. Droid: Check that both original commands are back

Reopen `/hooks` → **Effective**. Verify both original commands appear, neither has a marker, and there are no duplicates. Press Esc and leave Droid idle.

## 7. Helper: Report and replay

### Check what was saved

```sh
hooks report
```

```text
Hook capture report
  Hook              PostToolUse / Read
  Runs saved        1
  Original result   Failed (exit 1)
  Response type     Text
  Droid version     1.32.0 (unconfirmed; helper's droid --version)
```

**Runs saved** is `1`: the failing hook ran twice, but Hooks Replay saved only the first input. **Original result** describes that live run, not a replay. Your version line might differ.

### Reproduce the failure

```sh
hooks replay --original
```

The output includes a Python traceback. This excerpt shows what to look for:

```text
Original replay: using saved input offline.
TypeError: string indices must be integers, not 'str'

Original replay failed (exit 1).
```

Exit `1` and the same `TypeError` are expected. They show that the original command still fails on the saved input without another Droid turn.

### Verify the fix

```sh
hooks replay -- python3 fixed.py
```

```text
Replacement replay: using saved input offline.
{"systemMessage": "Processed inventory: FIRST_REPLAY_DUMMY"}

Replacement replay succeeded (exit 0).
```

The fixed hook reads `tool_response` as text. `FIRST_REPLAY_DUMMY` matches the value in `first.txt`, so you know it processed the first Read, not the second. Exit `0` means the fixed hook completed successfully.

The JSON comes from `fixed.py`, not from Hooks Replay. In a live run, Droid shows [`systemMessage`](https://docs.factory.com/harness/hooks#hook-output) to the user as a hook warning, not as a prompt to the model. Offline replay only prints it. It doesn't send anything to a running Droid session, change the saved input, or install the fix.

## Next steps

- [Clean up the trial](verify-demo.md#clean-up).
- [Verify the capture and replays byte for byte](verify-demo.md) in a fresh trial, or try [cancelling before a Read](verify-demo.md#cancel-before-the-first-read).
- [Capture and replay your own hook](capture-and-replay.md).
- [Prepare a support handoff](support-handoff.md) if you suspect an issue in Droid, the app, or Hooks Replay itself.
