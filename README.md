Hooks Replay saves the input from one Droid hook run so you can reproduce a failure and test a fix locally.

## Try it

[Install `hooks` and follow the two-terminal rehearsal](hooks-cli/README.md). The three commands you'll use are:

1. `hooks capture` — get ready to save the next time the selected hook runs.
2. `hooks report` — show six shareable facts about the completed capture.
3. `hooks replay --original` — feed the same input back into the original hook command, without another Droid turn.

## What's in this repo

- [`hooks-cli/`](hooks-cli/) — the working CLI, tests, and [install and rehearsal guide](hooks-cli/README.md).
- [`live-demo/`](live-demo/) — a deliberately failing hook, a fix, and fixtures for the demo.
- [`arm-restore-demo/`](arm-restore-demo/) — the earlier prototype, kept for reference.

See the [live evidence](evidence/v1/EVIDENCE.md) for what was verified with Droid.
