Hooks Replay saves the input from one Droid hook run so you can reproduce a failure and test a fix locally.

## Try it

[Install `hooks`](hooks-cli/README.md#install). From the repository root in **Helper**, set up the disposable project:

```sh
source live-demo/setup.sh
```

Copy the printed prompt and use the printed launch command in **Droid**. In **Helper**, start capture:

```sh
hooks capture
```

In Droid, open `/hooks`, press Tab until **Effective**, and check the marker. Press Esc to close, then send the prompt. Once the Helper shell prompt returns, report the capture and replay it against both commands:

```sh
hooks report
hooks replay --original
hooks replay -- python3 fixed.py
```

The original replay fails; the replacement shows the first file's inventory value. See the [two-terminal rehearsal](hooks-cli/README.md#rehearse-capture-and-offline-replay) for details and verification.

## What's in this repo

- [`hooks-cli/`](hooks-cli/) — the working CLI, tests, and [install and rehearsal guide](hooks-cli/README.md).
- [`live-demo/`](live-demo/) — a deliberately failing hook, a fix, and fixtures for the demo.
- [`arm-restore-demo/`](arm-restore-demo/) — the earlier prototype, kept for reference.

See the [live evidence](evidence/v1/EVIDENCE.md) for what was verified with Droid.
