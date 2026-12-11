# Present Hooks Replay in five minutes

**What to show:** Two Reads hit the same failing hook. Hooks Replay saves only the first input. The original command fails on that input offline, and the replacement succeeds.

**Set up:** Follow [the quickstart's first two steps](../docs/quickstart.md#1-helper-set-up-the-demo). Copy the **Test prompt** before starting capture. Keep **Helper** and **Droid** visible, with Droid at least 150 columns wide so the marker is easy to read.

## 1. Choose the failing hook

**Say:** “The Read succeeds. The hook that runs afterward fails. To reproduce the failure, we need the input the hook received.”

**Show:** Run `hooks capture` in Helper. Choose `1` (`python3 handler.py`) and press Enter to confirm. Show the case name and the marker. The other hook, `python3 quiet.py`, stays unchanged.

## 2. Confirm the change, then capture one run

**Say:** “The change is on disk. Before running a Read, we'll check that Droid loaded it.”

**Show:** Open `/hooks` → **Effective** in Droid. Match the marked row to the marker shown in Helper. Point out the unmarked quiet hook. If the marker is missing or duplicated, press Ctrl+C in Helper instead of continuing.

Press Esc and send the copied prompt. Show both `TypeError` failures (use Ctrl+O for details) and `PAIR_DONE`. When Helper returns to its shell prompt, show that it saved one input and restored the configuration. Reopen **Effective** in Droid to show both original commands.

## 3. Run both replays on the saved input

**Show:** Leave Droid idle. In Helper, run `hooks report` and point out **Runs saved: 1** and **Original result: Failed (exit 1)**. The report excludes the saved input. Then run `hooks replay --original` to show the same `TypeError` and exit `1`. Run `hooks replay -- python3 fixed.py`. Point out `FIRST_REPLAY_DUMMY` in the hook's JSON reply and exit `0`.

**Say:** “Same saved input, fixed hook. The JSON is its reply, and that inventory value came from the first saved Read.”

The staged failure is in `handler.py`, not evidence of a Droid bug. On this disposable capture, run `hooks report --export` and point out the original result, captured stdin, and replay details. In a real case, [review and redact the handoff](../docs/support-handoff.md) before sharing.

## Optional: show cancellation

Use a fresh trial and follow [Cancel before the first Read](../docs/verify-demo.md#cancel-before-the-first-read). Show the marker, cancel in Helper before sending the prompt, and show both original commands back in **Effective**. The next Read still runs the hook, but the cancelled case never saves input.

[Verify the results](../docs/verify-demo.md) separately from the presentation. [Clean up](../docs/verify-demo.md#clean-up) when finished, and keep captures and audits local.
