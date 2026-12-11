# Capture and replay a hook in your project

Save the exact stdin from the next run of a `PostToolUse/Read` command, then test your fix against those bytes. A **capture** is the saved input. A **case** is the local record that holds the capture and the original command's result.

## Before you begin

- [Install `hooks`](../hooks-cli/README.md#install) on macOS. For a practice run, use the [quickstart](quickstart.md) instead.
- Start Droid in the project you want to debug. Open a second terminal (Helper) at the same working directory. You need an [eligible command hook](cli-reference.md#supported-hook-configuration) in `.factory/hooks.json` there.
- Pause Reads in any other Droid session using the same configuration. Pause edits and config sync until restoration is complete. Capture applies to the project, so another session can claim the case before yours.

## 1. Choose the hook

In Helper, run:

```sh
hooks capture
```

If a numbered list appears, enter the number for the command you want. Enter with no number leaves the picker without starting a capture. Compare the selected command with the row in Droid's `/hooks` → **Effective** view. Decline with `N` or EOF if the row doesn't match or has a duplicate.

When the confirmation asks to temporarily wrap the command, press Enter or `Y`. `Project hook configuration updated.` means the helper replaced the selected command on disk. It doesn't mean Droid loaded that change.

## 2. Verify the marker, then trigger a Read

In Droid, reopen `/hooks` → **Effective**. Confirm the selected row starts with `: hr-<marker>;` and matches the marker in Helper. Only that hook should have the marker, and it shouldn't appear twice. Other distinct hooks can remain unmarked and run normally.

If the check fails, press Ctrl+C in Helper and [resolve the mismatch](troubleshooting.md#the-marker-is-missing-or-duplicated) before triggering a Read.

Press Esc to close the view, then run the Read you want to capture. The first matching dispatch to claim the case saves its input, attempts to restore the original configuration, and runs the original command with the same bytes. If two Reads overlap, the first to claim the case wins, not necessarily the Read you started first. You can't capture a run that's already finished.

## 3. Check restoration

In Helper, wait for `Capture complete. Ready to report or replay.` and check the restoration message separately. `Original project hook configuration restored on disk.` means the original configuration is back on disk. In each affected Droid session, reopen **Effective** to check that the original command is back without a marker, or exit the session. Don't remove the CLI installation while a session can still use the temporary command.

If Helper closes unexpectedly, the case can stay armed. Run `hooks cancel` from the same working directory before continuing if you no longer want to save the next input. If restoration failed, [review the conflict before recovering](troubleshooting.md#the-original-configuration-didnt-restore).

## 4. Test the original command and the fix

Use the same case for both replays. The commands here omit the case name because there's only one case in the project. If there are multiple, [specify the name](cli-reference.md#select-a-case) in both commands.

Replay uses the recorded working directory but your current environment. It runs code locally and can repeat side effects, such as writing a file or calling a downstream service. Only run commands you trust. Use an isolated target for anything that can affect external state.

First, check whether the original command still fails:

```sh
hooks replay --original
```

Then run your replacement. This example assumes you've written `fixed.py` in the recorded working directory:

```sh
hooks replay -- python3 fixed.py
```

Check the replacement's output against what the original Read should produce, not just its exit status. Replay doesn't reconstruct the original environment or prove downstream delivery.

### Apply the fix in Droid

Replay doesn't update your hook script or `.factory/hooks.json`. To use the fix on future Reads, first [confirm restoration](#3-check-restoration). Then update the original script or change the hook command in `.factory/hooks.json` to point to the replacement.

Reopen `/hooks` → **Effective** and check that the intended command is loaded without the capture marker. Run a fresh Read and verify the hook's behavior in Droid before calling the fix done.

## 5. Review the report and delete the case

```sh
hooks report
```

The report describes the original captured run, not either replay. Review it before sharing. Don't share `event.json`, configuration snapshots, audit files, or replay output, which can contain file contents or other private data. See the [report fields and storage location](cli-reference.md#hooks-report).

When you no longer need the capture, run `hooks status` to check its state and case name. Then run `hooks delete` followed by that case name. You must wait for any in-flight capture and resolve restoration before you delete the case.
