# Hooks Replay: five-minute demo

Use two terminals: **Helper** for shell commands and **Droid** for the running session. Give Droid at least 150 columns so the marker is easy to see. The [install and rehearsal guide](../hooks-cli/README.md) has the copy-and-paste commands, verification checks, and cleanup steps.

## Before the demo

In **Helper**, follow step 1 of [Rehearse capture and offline replay](../hooks-cli/README.md#rehearse-capture-and-offline-replay) to make a fresh demo project outside the checkout. **Copy the two-Read prompt now.** After you start `hooks capture`, Helper will not have a shell prompt until it finishes or you cancel.

In **Droid**, start the session in the printed directory. If Droid asks whether to trust the disposable demo folder, check the displayed path and choose **Trust this folder**. Open `/hooks` → **Effective** and show the single Project row for `python3 handler.py`. Close the view.

## 1. Choose what to save

**Say:** “The file read succeeds, but the hook that runs afterward fails. We need the input Droid sent to that hook, not just the prompt the developer typed.”

**Helper:** Run `hooks capture`. Read the three labeled lines:

```text
Runs after: Droid reads a file
Command: python3 handler.py
Event: PostToolUse/Read
Capture the next run of this hook? [Y/n]
```

Press Enter. Point out the case name, **Project hook configuration updated.**, and the line **Before the next read, open /hooks → Effective and look for hr-…**.

## 2. Confirm, then run two reads

**Say:** “The file changed on disk. Let's check that Droid has loaded it before we read anything.”

**Droid:** Open `/hooks` → **Effective**. Find the single row starting with `: hr-<marker>;`, matching the marker shown in Helper. If it is missing or duplicated, press Ctrl+C in Helper and do not send the prompt. Otherwise close the view and paste the prompt copied during setup.

Show both TypeErrors (Ctrl+O opens native details) and `PAIR_DONE`. Wait for the Helper shell prompt to return. Point out the final lines:

```text
Saved input from one hook run.
Original project hook configuration restored on disk.
Capture complete. Ready to report or replay.
```

If the hook result is still pending when the first line appears, that line reads `Saved input from one hook run. Waiting for the hook result.`

**Say:** “The original hook command ran twice. Only the input from the first run was saved.” Reopen **Effective** in Droid to show `python3 handler.py` again.

## 3. Share the report and replay the same input

**Helper:** With Droid idle, follow steps 5 and 6 of the rehearsal guide in order. Step 5 checks the capture, runs `hooks report`, and sets `case_dir` for step 6. Point to the report's six fields: event, tool, Droid version, `invocations`, exit status and Read result type. The report attributes the version to the helper's `droid --version`, not the running session. No file contents, commands, or local paths are in the report.

In step 6, show the original replay's TypeError and exit 1, then the corrected replay's exit 0. After the check against `first.txt`, show the printed `fixed-output.json` with `FIRST_REPLAY_DUMMY`, not the value from the second fixture.

**Say:** “Same input, different command. We reproduced the failure and verified the fix without another Droid turn.”

## Optional: cancel before saving input

Use the fresh copy and pre-copied prompt in [Rehearse cancellation before a Read](../hooks-cli/README.md#rehearse-cancellation-before-a-read). Start **Droid** in the fresh copy. If Droid asks whether to trust the disposable demo folder, check the displayed path and choose **Trust this folder**. Start `hooks capture`, press Enter, confirm the marker in **Droid**, then press Ctrl+C in **Helper** without running a tool. Show both outcomes:

```text
Cancelled before saving any hook input.
Original project hook configuration restored on disk.
```

Check the original hook command in **Effective** before sending the pre-copied prompt. One hook run should fail as before, with no saved input.

Follow the guide to delete finished cases. Keep saved input and audit data private. Share only the reviewed report.
