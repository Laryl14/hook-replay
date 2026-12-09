# Hooks Replay: five-minute demo

Use two terminals: **Helper** for shell commands and **Droid** for the running session. Give Droid at least 150 columns so the marker is easy to see. The [install and rehearsal guide](../hooks-cli/README.md) has the copy-and-paste commands, verification checks, and cleanup steps.

## Before the demo

In **Helper**, start at the repository root:

```sh
source live-demo/setup.sh
```

**Copy the two-Read prompt now.** After you start `hooks capture`, Helper will not have a shell prompt until it finishes or you cancel.

In **Droid**, paste the printed launch block. If Droid asks whether to trust the disposable demo folder, check the displayed path and choose **Trust this folder**. Open `/hooks`, press Tab until **Effective**, and show the single Project row for `python3 handler.py`. Press Esc to close.

## 1. Choose what to save

**Say:** “The file read succeeds, but the hook that runs afterward fails. We need the input Droid sent to that hook, not just the prompt the developer typed.”

**Helper:**

```sh
hooks capture
```

Read the three labeled lines:

```text
Runs after: Droid reads a file
Command: python3 handler.py
Event: PostToolUse/Read
Capture the next run of this hook? [Y/n]
```

Press Enter. Point out the case name, **Project hook configuration updated.**, and the line **Before the next read, open /hooks → Effective and look for hr-…**.

## 2. Confirm, then run two reads

**Say:** “The file changed on disk. Let's check that Droid has loaded it before we read anything.”

**Droid:** Open `/hooks` and press Tab until **Effective**. Find the single row starting with `: hr-<marker>;`, matching the marker shown in Helper. If it is missing or duplicated, press Ctrl+C in Helper and do not send the prompt. Otherwise press Esc and paste the prompt copied during setup.

Show both TypeErrors (Ctrl+O opens native details) and `PAIR_DONE`. Wait for the Helper shell prompt to return. Point out the final lines:

```text
Saved input from one hook run.
Original project hook configuration restored on disk.
Capture complete. Ready to report or replay.
```

If the hook result is still pending when the first line appears, that line reads `Saved input from one hook run. Waiting for the hook result.`

**Say:** “The original hook command ran twice. Only the input from the first run was saved.” Reopen **Effective** in Droid to show `python3 handler.py` again.

## 3. Share the report and replay the same input

**Helper:** With Droid idle, enter these commands one at a time:

```sh
hooks report
hooks replay --original
hooks replay -- python3 fixed.py
```

Point out the six report fields and that `invocations` is `1`. The report does not include file contents, commands, or local paths. The original replay shows the same TypeError and `Original replay failed (exit 1).` The replacement shows `FIRST_REPLAY_DUMMY` and `Replacement replay succeeded (exit 0).` Run the [exact verification checks](../hooks-cli/README.md#verification) separately, not on screen.

**Say:** “Same input, different command. We reproduced the failure and verified the fix without another Droid turn.”

## Optional: cancel before saving input

Use `source live-demo/setup.sh --cancel` from the repository root to get a fresh copy and the one-Read prompt. Copy it before starting capture. Paste the printed launch block in **Droid**. If Droid asks whether to trust the disposable demo folder, check the displayed path and choose **Trust this folder**. Start `hooks capture`, press Enter, confirm the marker in **Droid**, then press Ctrl+C in **Helper** without running a tool. Show both outcomes:

```text
Cancelled before saving any hook input.
Original project hook configuration restored on disk.
```

Check the original hook command in **Effective** before sending the pre-copied prompt. One hook run should fail as before, with no saved input.

Follow the guide to delete finished cases. Keep saved input and audit data private. Share only the reviewed report.
