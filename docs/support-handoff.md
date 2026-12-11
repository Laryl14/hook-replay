# Prepare a support handoff

When a hook issue might come from Droid, the app, or Hooks Replay, give engineering enough context to reproduce it without sharing the captured input.

The demo's original hook throws a `TypeError` when replayed on the same input, and the replacement succeeds. That's evidence that the demo script's fix works, not evidence of a Droid bug. Escalate when there is a product behavior to investigate, such as a missing dispatch, a reload problem, or a difference between clients using the same hook.

## Export and complete the handoff

From the same working directory where you ran capture:

```sh
hooks report --export
```

For a completed demo capture, the output starts like this:

```text
# Hooks Replay engineering handoff

## Recorded by Hooks Replay

- Hook: `PostToolUse/Read`
- Capture state: `complete`
- On-disk restoration state: `restored`
- Original hook process outcome: Exit 1
- Read response type: Text (`str`)
```

`Exit 1` is the original demo hook's result, not an export error. Copy the Markdown from the terminal, or save it to a file:

```sh
hooks report --export > handoff.md
```

If the project has multiple cases, add the case name before `--export`. The export uses recorded metadata even when the case doesn't have saved input or a result. It doesn't open captured input, run a hook, change the case, or send anything.

Under **Complete before sending**, fill in where the Read came from and the client and runtime versions you can confirm. Leave unknown values as **Unknown**. In particular, the helper's version probe doesn't identify the originating app or confirm the version that ran the hook. Describe what you expected, what happened, how to reproduce it, and who or what is affected.

Review the handoff before sharing it through the appropriate support channel. If you add an error excerpt, redact private details. Don't attach raw captures, configuration snapshots, transcripts, or unreviewed hook output.

### If `--export` isn't recognized

If you see `unrecognized arguments: --export`, run `hooks report --help` in the same terminal. If `--export` is missing and you're using the demo, finish or cancel any active capture and confirm restoration. Then rerun `source live-demo/setup.sh` from the repository root and [capture a new case](quickstart.md). Setup installs the CLI from this checkout in a fresh demo project. It doesn't carry over old cases.

## If no case exists

If the issue occurred before capture created a case, copy this template instead:

```markdown
# Hook issue handoff

- Hook event and tool:
- Surface (CLI, desktop, web, IDE, headless, or other): Unknown
- Client name and version: Unknown
- Confirmed Droid runtime version: Unknown
- OS version and architecture:
- Expected behavior:
- Actual behavior:
- Minimal reproduction steps:
- Impact and frequency:
- Reviewed evidence excerpt (optional):
```
