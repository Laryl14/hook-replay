# Install Hooks Replay

Install the `hooks` command from this checkout to debug a `PostToolUse/Read` hook in your own project. To try it without a persistent install, start with the [disposable quickstart](../docs/quickstart.md).

## Install

On macOS, make sure `droid` and Python 3.11 or later are on your `PATH`, and that your shell searches `~/.local/bin`. Run this from the repository root:

```sh
python3 -m venv ~/.local/share/hook-replay/venv &&
  ~/.local/share/hook-replay/venv/bin/pip install ./hooks-cli &&
  mkdir -p ~/.local/bin &&
  ln -s ~/.local/share/hook-replay/venv/bin/hooks ~/.local/bin/hooks
```

The virtual environment keeps the install separate from system or Homebrew Python. The install might download build dependencies. If `~/.local/bin/hooks` already exists, the last step stops without replacing it. Check what `command -v hooks` points to before proceeding.

Confirm you can run the installed command:

```sh
hooks --help
```

The help lists `capture`, `status`, `cancel`, `recover`, `report`, `delete`, and `replay`. If the shell can't find `hooks`, add `~/.local/bin` to your `PATH` and try again.

Don't move or remove the virtual environment while a Droid session can still use the temporary hook command. [Confirm restoration in Droid](../docs/capture-and-replay.md#3-check-restoration) first, or exit the affected sessions once the file is restored.

## Capture and replay

[Capture and replay a hook in your project](../docs/capture-and-replay.md), or look up a command in the [CLI reference](../docs/cli-reference.md).

<a name="technical-notes-supported-hook-configuration"></a>
<a name="known-limitations"></a>

See [supported hook configuration](../docs/cli-reference.md#supported-hook-configuration) and [troubleshooting](../docs/troubleshooting.md) if Hooks Replay can't select, capture, or restore a hook.

## Rehearse capture and offline replay

[Try the two-terminal quickstart](../docs/quickstart.md) to reproduce a demo failure and test the fix.

## Rehearse cancellation before a Read

[Cancel before the first Read](../docs/verify-demo.md#cancel-before-the-first-read) in a fresh disposable project.

## Verification

<a name="capture-restoration-and-first-read"></a>
<a name="replay-exit-codes-output-and-saved-input"></a>
<a name="cancellation"></a>
<a name="cleanup"></a>

[Verify and clean up a demo run](../docs/verify-demo.md) for exact checks of input bytes, exit codes, and restoration. See the [automated results](AUTOMATED-RESULTS.md) for the historical test run.
