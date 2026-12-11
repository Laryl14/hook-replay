# What passed in the Hooks Replay v1 rehearsal

All eight release criteria passed in the final v1 live rehearsal. This page records that test, not the behavior of every later build. To run the current demo, see [Verify a Hooks Replay demo](../../docs/verify-demo.md).

## Test environment

The rehearsal used macOS, unmodified Droid 1.27.0, Python 3.13.3, and the installed `hooks` CLI. Tuistory 0.12.0 drove Droid in a disposable copy outside the checkout. The installed module matched `8947b90` byte for byte. Raw captures, audits, and terminal snapshots stayed local.

## Acceptance criteria

The tested build refused two commands under a literal `Read` matcher (criterion 3). The [current CLI](../../docs/cli-reference.md#supported-hook-configuration) offers a picker for distinct eligible commands. The table preserves the original verdict.

| Criterion | Live test | Live observation and verdict |
| --- | --- | --- |
| 1. Identify the hook | Run `hooks capture` while Droid is idle. Compare the prompt with `/hooks` → Effective. | **Pass.** The prompt showed `After Droid reads a file`, `python3 handler.py`, `PostToolUse/Read`, and `Capture the next run of this hook? [Y/n]`. No selector or case name was required. One unarmed `Project` row matched the prompt. |
| 2. Confirm or decline | Decline with N; arm with Enter; arm a later fresh case with Y. Run LS before the first Read. | **Pass.** N left the config byte-identical at mode `0644` and created no case. Enter and Y generated separate cases, printed `Installed on disk.` and `Waiting for the next file read. Continue working in Droid.`, and changed only the selected command. Effective showed one matching case marker with no duplicate, at 150 columns. LS completed while the case remained waiting, with no event, result, or handler call. |
| 3. Refuse ambiguity | Run the installed CLI against a separate config with two command entries under one literal `Read` matcher. | **Pass.** The CLI reported that capture requires exactly one matching `PostToolUse/Read` command and that it found two. It exited 1 before prompting, created no case, and left bytes and mode unchanged. |
| 4. Capture once without changing live behavior | Read `first.txt` and then `second.txt` inside one Script call. Check the native detail view, handler audit, and case. | **Pass.** The audit showed one invocation per fixture, 237.7 ms apart. The one saved event matched the first audit entry's length and SHA-256, not the second. Both native rows showed the staged TypeError and exit 1. The turn completed. |
| 5. Restore after capture or cancellation | Use `cmp`, check mode, and reopen Effective after capture and after `hooks cancel`. Run one Read following cancellation. | **Pass.** Both paths restored the exact original bytes and mode `0644`. Effective again showed only the original Project command. The cancelled case had no event or result before or after the next Read, which invoked the original once. |
| 6. Reproduce the failure offline | With Droid idle, run `hooks replay --original` for the captured case. | **Pass.** The original command produced the same TypeError and exit 1. One offline audit entry matched the first Read's stdin by length and digest. No new Droid turn or Read ran. |
| 7. Verify the fix on the same input | Run `hooks replay -- python3 fixed.py` and compare output against the independent fixtures. Check the capture after both replays. | **Pass.** The command exited 0 and returned exactly the inventory value from `first.txt`, not `second.txt`. The saved event bytes and modification time were unchanged. |
| 8. Provide a shareable report | Run `hooks report` on the completed case; check the exact fields, owner and modes. Also try a cancelled case. | **Pass.** The report showed only the six fields below. The independent observations matched the count, outcome, Read result type, and binary version; the report marked its own version probe as unconfirmed for the session. The case directory was user-owned at `0700`, and its files were `0600`. The cancelled case was refused. |

The recorded run produced this report:

```json
{
  "event": "PostToolUse",
  "tool": "Read",
  "droid_version": "1.27.0 (unconfirmed; helper's droid --version)",
  "invocations": 1,
  "exit_status": 1,
  "read_response_type": "str"
}
```

## Check project-wide capture

In a separate live check (`5ac9999`), two Droid sessions sharing the disposable project showed the same case marker. Both received Read prompts concurrently. Each turn completed with one audited hook run, 249.9 ms apart. The single saved input matched exactly one audit entry. Both sessions showed the original command after restoration.

This confirmed one capture across the project, not isolation by session. It didn't show that both dispatches reached the claim lock at the same time.

## Timing and size

| Measurement | Observed result |
| --- | --- |
| Live config replacement → first Effective observation, unarmed navigation check | Temporary command marker and subsequent restoration each visible within 1.870 s. This includes opening and navigating the panel, so it is an upper bound, not Droid's internal reload time. |
| Live consent → first Effective observation, final installed wrapper | 2.848 s for the paired-Read case and 3.372 s for the cancellation case. Includes key delivery, the helper's install and waiting checks, and panel navigation. |
| Live larger input → result file readiness (`5ac9999`) | An 8,176,000-byte fixture tested through Droid produced 66,127 serialized stdin bytes (65,535 Read response characters), independently matched to handler stdin. `result.json` first appeared 58.3 ms after `event.json` in a single trial sampled every 2 ms. The Read response did not approach the helper's 8 MiB input limit; the automated near-limit run covers that boundary separately. |

### Measure cold-process overhead

The automated benchmark ran seven paired trials per size on the final installed build. It used a synthetic Read envelope and fresh processes without flushing the filesystem cache. Values are median (minimum–maximum), in milliseconds.

| Measurement | 256 bytes | 8,388,608 bytes (8 MiB) |
| --- | ---: | ---: |
| Direct child start | 28.73 (23.56–37.50) | 24.91 (23.31–35.28) |
| Wrapped child start | 94.13 (86.64–263.51) | 146.78 (138.84–160.61) |
| Added child-start time, paired | 65.95 (56.63–226.91) | 119.74 (111.50–137.30) |
| Direct end to end | 34.88 (28.67–42.43) | 78.37 (74.37–87.31) |
| Wrapped end to end | 105.94 (98.05–296.33) | 164.12 (156.26–181.81) |
| Added end-to-end time, paired | 72.51 (63.51–254.03) | 85.32 (76.60–107.44) |
| Child finish → reportable manifest | 5.21 (3.43–17.61) | 4.91 (4.25–6.22) |
| Reportable manifest → new `hooks report` process exits | 72.42 (49.31–198.93) | 55.54 (52.31–67.25) |

Every 8 MiB trial captured and forwarded identical bytes. The largest wrapped end-to-end time was 181.81 ms at that size and 296.33 ms across both sizes. These results describe the tested host and commands, not a guarantee for other hooks or environments.

## Automated checks

The recorded build passed **70 tests in 24.53 s**: 32 selection and consent, 12 dispatch and contention, 18 restoration and faults, 7 report/replay/privacy, and 1 clean install. [Read the automated results](../../hooks-cli/AUTOMATED-RESULTS.md) for the full breakdown. The automated tests didn't run Droid.

| Criteria | Automated result |
| --- | --- |
| 1–3 | **Pass.** Prompt formatting, Enter/Y/y/N/EOF, marker format, single-command replacement, zero and multiple matches, broad/list/regex classification, overlays, and config edits after inspection. |
| 4 | **Pass.** Exact stdin, stdout, stderr, exit and signal parity. Two independent dispatch processes yielded one capture. Exact-limit input was captured; oversize input was forwarded in full without saving an event. Cached and malformed-case wrappers passed through. |
| 5 | **Pass.** Both cancel/claim orders, Ctrl+C, interrupted arm and restore, external modifications, ENOSPC and EACCES, and a hard kill after saving input. Recovery preserved external edits and did not retry the handler. |
| 6–7 | **Pass.** Both replay entry points used the same immutable input and recorded working directory; the correction's output was checked. |
| 8 | **Pass.** The exact six-field allowlist excluded private canaries; unsafe storage and symlinked data were refused, and storage was owner-only. |
