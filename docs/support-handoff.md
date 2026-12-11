# Prepare a support handoff

When a hook issue might come from Droid, the app, or Hooks Replay, give engineering the recorded outcome and a test case they can replay. Use a non-sensitive test file when you can. The export includes unredacted hook input, command, and working directory when available.

The demo's original hook throws a `TypeError` when replayed on the same input, and the replacement succeeds. That's evidence that the demo script's fix works, not evidence of a Droid bug. Escalate when there is a product behavior to investigate, such as a missing dispatch, a reload problem, or a difference between clients using the same hook.

## Export and complete the handoff

From the same working directory where you ran capture:

```sh
hooks report --export
```

For a completed demo capture, the handoff's recorded details include:

```text
## Recorded by Hooks Replay

- Case: `case-0123456789ab`
- Hook: `PostToolUse/Read`
- Capture state: `complete`
- On-disk restoration state: `restored`
- Original hook process outcome: Exit 1
- Read response type: Text (`str`)
```

`Exit 1` is the original demo hook's result, not an export error. The terminal uses the CLI's normal colors. To save plain Markdown, redirect the output to a new file in a private location:

```sh
(umask 077; hooks report --export > handoff.md)
```

If the project has multiple cases, add the case name before `--export`. A case can have saved input even when its result is unavailable. Export includes the saved stdin unchanged when it can read it safely. It doesn't run the hook, change the case, or send anything.

Under **Complete before sending**, fill in where the Read came from and the client and runtime versions you can confirm. The helper's version probe doesn't identify the originating app or confirm the version that ran the hook. Describe the expected and observed Droid behavior, how to reproduce it in the client, and who or what is affected. Hook stdout and stderr aren't recorded. Add a reviewed traceback or runtime log excerpt if it helps.

The **Reproduce the recorded run** section gives the local replay command and the captured stdin for engineers with only the handoff. The JSON block preserves the captured bytes; the newline before the closing fence belongs to Markdown, not to stdin. Use a trusted copy of the hook and adapt local paths or dependencies as needed. The export doesn't capture the original environment.

Review and redact the handoff before sharing it through a private support channel. Check the input, command, working directory, and any excerpts for private file contents, paths, and secrets. Don't attach the case directory, configuration snapshots, transcripts, or unreviewed hook output.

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
