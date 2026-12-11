# Hooks Replay

Reproduce a Droid hook failure with the exact input the hook received. Hooks Replay saves the next run of one project `PostToolUse/Read` command. After capture, run the original command and your fix on the same input without starting another Droid turn.

## Get started

| I want to… | Start here |
| --- | --- |
| See a failure and test a fix | [Try the quickstart](docs/quickstart.md) in a disposable project. No separate install step. |
| Debug a hook in my project | [Install `hooks`](hooks-cli/README.md#install), then [capture and replay a hook](docs/capture-and-replay.md). |
| Look up a command or output field | [CLI reference](docs/cli-reference.md). |
| Cancel a capture or fix a restore conflict | [Troubleshoot a case](docs/troubleshooting.md). |

Hooks Replay runs on macOS with Python 3.11 or later. It temporarily edits the project's `.factory/hooks.json`. Check `/hooks` → **Effective** in Droid before triggering a capture and again after the original configuration is restored. A capture is project-wide, not tied to one Droid session.

Keep case files local. `hooks report --export` includes the unredacted hook input and replay details. [Review and redact the handoff](docs/support-handoff.md) before sharing it.

## Demo and project history

- [Present the demo](live-demo/DEMO-SCRIPT.md) or [verify the demo results](docs/verify-demo.md).
- [Read the v1 live evidence](evidence/v1/EVIDENCE.md) and [automated results](hooks-cli/AUTOMATED-RESULTS.md) for the specific builds tested.
- Follow the [runtime proposal](hooks-replay-design-sections.md), [standalone design](hooks-replay-v1-standalone-design.md), and [implementation handoff](specification.md) to see how the design changed. The [earlier prototype](arm-restore-demo/DEMO.md) uses different commands from today's CLI.
