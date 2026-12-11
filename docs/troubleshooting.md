# Troubleshoot a Hooks Replay case

Start here if the capture is still waiting, the case can't be replayed, or the original hook wasn't restored.

## Check the case

From the same working directory where you started capture, run:

```sh
hooks status
```

If there are multiple cases, add the case name printed by `hooks capture`. If you used `HOOK_REPLAY_HOME`, set it to the same path again.

Read the capture and restoration messages separately. Complete capture means input and a result are saved. Restored on disk means the original config is back on disk. Only `/hooks` → **Effective** shows whether your Droid session reloaded it.

## The marker is missing or duplicated

1. Don't send a Read. If Helper is still waiting, press Ctrl+C there. If Helper closed, run `hooks cancel` or specify the case name if needed.
2. Verify restoration in Helper. Reopen `/hooks` → **Effective** in Droid and verify the original command.
3. Check that both terminals are in the same project and that the hook is [supported](cli-reference.md#supported-hook-configuration). Check for a competing command, a disabled hook, or a source the helper can't inspect.
4. Start a fresh capture only after you can identify the intended command. Don't rely on a sleep or a file check as proof that Droid reloaded it.

## The case is still waiting after a Read

The Read might not have reached the marked command. A nonmatching tool doesn't consume a case, and if the wrapper can't get the project lock in time, the original command can run while the case stays armed.

Check the case and the marker before trying another Read. If your intended run already happened, cancel rather than capture an unrelated input. If a different session claimed the case, pause overlapping sessions and start a fresh capture when the project's original configuration is back.

## Input was saved, but I can't report or replay

If the case says it's waiting for the hook result, let the original command finish. A saved input alone is not enough. If the case is incomplete, read the reason shown by `hooks status`. An interruption, storage error, or [oversized input](cli-reference.md#capture-size-limit) can leave no usable capture. The helper doesn't retry the original command to fill in a result. You can still [export the recorded case state](support-handoff.md) if you suspect a product issue.

Fix the underlying issue, confirm restoration, and capture again if you can reproduce the Read safely.

## The original configuration didn't restore

If the helper couldn't restore automatically, keep other sessions, config editors, and sync paused. Don't overwrite the current file blindly. The helper restores automatically only when the current file still matches the temporary snapshot with the expected metadata. If it already matches the original, the helper records restoration without rewriting it.

1. Identify the case with `hooks status`. Compare `.factory/hooks.json` with `original.json` and `armed.json` in the [private case directory](cli-reference.md#private-case-storage). Keep these files local.
2. Save a separate local copy of any edits. If you decide to put the original back, restore the bytes from `original.json` and the original permissions and group from `mode` and `gid` in `case.json`. The snapshot itself is private (`0600`), so don't copy its permissions. The recorded mode is decimal: for example, `420` is `0644` in octal. On macOS, `stat -f '%Lp %g' .factory/hooks.json` shows the current octal mode and numeric group ID.
3. Run `hooks recover` (with the case name if needed). Confirm `Original project hook configuration restored on disk.` before reapplying the edits.
4. Reopen **Effective** in every affected Droid session and check that the temporary command is gone, or exit the session. Keep the CLI installed until those sessions can't use the temporary command. Then reapply any saved edits.

Use **cancel** to stop a case that's still waiting. Use **recover** to reconcile an interrupted operation or verify restoration after resolving a conflict. Recover doesn't re-arm a case or rerun the original hook.

## Replay can't start or returns a different result

Check that the command and recorded working directory still exist. The replay provides the original stdin, not the original environment, credentials, or downstream state. Use a trusted command and an isolated destination when checking side effects.
