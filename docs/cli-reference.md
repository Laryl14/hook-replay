# Hooks Replay CLI reference

Run `hooks` from the working directory that contains the target `.factory/hooks.json`. For step-by-step instructions, see [Capture and replay a hook](capture-and-replay.md).

The `hooks` CLI and live demo setup use color for terminal messages, including the headings and outcomes in `hooks report --export`. Set `NO_COLOR=1` to turn it off. Color is also off when `TERM=dumb`, when output is redirected, and in JSON reports.

## Commands

| Command | What it does | Expected result |
| --- | --- | --- |
| `hooks capture` | Prompts to capture the next run of one eligible command. | Prints a case name and marker after confirmation, then waits for capture or cancellation. Check **Effective** in Droid before a Read. |
| `hooks status [case]` | Inspects the case. | Shows capture progress and configuration restoration separately. It doesn't show what Droid has loaded. |
| `hooks cancel [case]` | Cancels a waiting capture and attempts to restore the configuration. | If cancellation wins, the case has no saved input. If a run already started, the command refuses to cancel. |
| `hooks recover [case]` | Reconciles an interrupted case and retries guarded restoration. | Prints case status. Check the restoration message before starting another capture. |
| `hooks report [case] [--json]` | Summarizes the original run of a complete case. | Prints the report. It doesn't run the hook again. |
| `hooks report [case] --export` | Prepares an engineering handoff with the recorded run and replay details. | Prints editable Markdown with unredacted hook input when available. |
| `hooks replay [case] --original` | Runs the recorded shell command with the saved input. | Forwards the command's output and exit status or signal. |
| `hooks replay [case] -- <program> [args...]` | Runs the named program and arguments with the saved input, without an extra shell. | Same behavior as the original replay, but uses the supplied command. |
| `hooks delete <case>` | Removes the named local case. | Prints `Deleted case <case>.` if the case is no longer outstanding. |

## Select a case

`hooks capture` generates a case name and takes no arguments. For commands with `[case]`, omit the name only if there's exactly one case for this project. Otherwise use the name printed when you started capture. `hooks delete` always requires a name.

Run `hooks status <case>` to distinguish a saved input, a recorded result, and config restoration. Except for `hooks report --export`, commands that open existing cases also check for interrupted operations and can finish guarded restoration. See [Troubleshoot a case](troubleshooting.md) if the state isn't what you expected.

## Supported hook configuration

Hooks Replay selects `type: "command"` hooks under `PostToolUse` with the literal matcher `"Read"` in the working directory's `.factory/hooks.json`. Use strict UTF-8 JSON, not JSONC. Commands must be nonempty shell strings, without a separate `args` field. If several distinct eligible commands exist, the picker lists them in file order; only the chosen command is replaced.

Capture stops if a duplicate or a competing command makes selection unsafe. That includes a command that can match Read under `*`, an omitted or empty matcher, or a `,` or `|` list. It also refuses unclassified matchers, already wrapped commands, unsafe file metadata, and config changes while you choose or confirm a command.

The helper checks known project and user sources for conflicts, including ancestor `.factory` directories through the Git root for a nested workspace. It looks at `settings.local.json`, `settings.json`, and other standalone `hooks.json` files, using a scope's legacy `hooks/hooks.json` only when its standalone file is absent. It can refuse a known conflict even if Droid would deduplicate or override it. It doesn't resolve runtime `--settings`, managed rules, or plugin hooks. Verify the actual loaded command in **Effective**. See the [public Droid hooks docs](https://docs.factory.com/harness/hooks) for how Droid resolves these sources.

## Capture size limit

The maximum capture is **8 MiB of serialized stdin**, including the JSON envelope. At exactly 8 MiB, the input is eligible to be saved. Above 8 MiB, Hooks Replay forwards the full stream to the original command where possible but doesn't save it. The case is incomplete and can't be replayed. You can still use `hooks report --export` to report its state.

## `hooks report`

Run `hooks report --json` to request JSON explicitly. `hooks report` uses readable labels when stdout is a terminal and returns JSON when stdout is redirected or piped. Both formats report the original run, never a replay.

Example JSON from a completed case:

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

| Field | Meaning |
| --- | --- |
| `event` | Hook event, `PostToolUse`. |
| `tool` | Tool that triggered the hook, `Read`. |
| `droid_version` | The helper's `droid --version` output, reduced to the version if available. This isn't confirmation of the running session's version. |
| `invocations` | Number of saved runs in this case, `1`. It doesn't count other runs of the command. In the terminal, see **Runs saved**. |
| `exit_status` | The original command's numeric exit code, or a string such as `"signal SIGTERM"`. In the terminal, see **Original result**. |
| `read_response_type` | Type of `tool_response`, for example `"str"` for text or `"dict"` for an object. If absent, the value is `"missing"`. |

The terminal summary and JSON report exclude commands, paths, input values, and raw hook output. Review them before sharing.

### Export an engineering handoff

```sh
hooks report --export
```

The handoff includes the case ID, original hook outcome, version and host details, recorded command and working directory, and the saved stdin. **It can contain private file contents, paths, or secrets.** Review and redact it before sending it through a private support channel. Don't combine `--export` with `--json`.

Export works for waiting, cancelled, incomplete, and complete cases, including ones that need restoration. It marks missing or unreadable input as **Unavailable**. Export doesn't run the hook, recover the case, or send anything. It leaves the originating surface, client version, and confirmed runtime version unknown for support to fill in. See [Prepare a support handoff](support-handoff.md) for how to save and review the Markdown.

## `hooks replay`

Choose exactly one of `--original` or `--` followed by a command. Both modes require a complete case with saved input and a recorded result. They read the same unchanged bytes, run in the recorded working directory, and use your current environment. `--original` runs the recorded shell command through `/bin/sh`; the replacement form passes the program and arguments directly.

When both stdout and stderr are terminals, replay writes an announcement and an outcome line to stderr. For example:

```text
Replacement replay: using saved input offline.

Replacement replay succeeded (exit 0).
```

When either stream is redirected or piped, replay omits those two lines. It doesn't change the command's stdout, stderr, or exit status. Replay can still emit its own error if it can't start the command.

## Private case storage

The default location is `~/Library/Application Support/hook-replay/<project-id>/<case>/`. The project ID is the SHA-256 of the absolute, canonical `.factory/hooks.json` path.

To use a different base directory, set `HOOK_REPLAY_HOME` to an absolute path outside the checkout. Use the same setting for capture and subsequent commands. The base directory and case directories must be owned by you with mode `0700`, and case files use `0600`. Symlinked and unsafe locations are refused.

Keep `event.json`, `case.json`, `original.json`, `armed.json`, and other case files local. Treat the Markdown handoff as sensitive too.
