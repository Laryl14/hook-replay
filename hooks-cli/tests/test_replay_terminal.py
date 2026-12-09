from contextlib import ExitStack
import os
import pty
import shlex
import signal
import subprocess
import sys
import tty

import pytest

from conftest import event, group


def read_terminal(fd):
    output = bytearray()
    while True:
        try:
            block = os.read(fd, 4096)
        except BlockingIOError:
            break
        if not block:
            break
        output.extend(block)
    return bytes(output)


def replay(project, arguments, terminal_stdout, terminal_stderr):
    with ExitStack() as stack:
        streams = []
        for terminal in (terminal_stdout, terminal_stderr):
            streams.append(pty.openpty() if terminal else None)
            if terminal:
                master, slave = streams[-1]
                stack.callback(os.close, master)
                stack.callback(os.close, slave)
                os.set_blocking(master, False)
                tty.setraw(slave)  # Compare exact bytes without terminal newline mapping.
        with subprocess.Popen(project.cli + arguments, cwd=project.path, env=project.env,
                              stdout=streams[0][1] if streams[0] else subprocess.PIPE,
                              stderr=streams[1][1] if streams[1] else subprocess.PIPE) as proc:
            out = proc.communicate(timeout=5)
            # macOS may discard unread output when the last slave closes.
            return proc.returncode, *(read_terminal(pair[0]) if pair else data
                                      for pair, data in zip(streams, out, strict=True))


@pytest.mark.parametrize("original", [True, False], ids=["original", "replacement"])
@pytest.mark.parametrize("result", ["success", "nonzero", "signal", "launch-failure"])
@pytest.mark.parametrize("terminal_stdout, terminal_stderr", [
    (True, True), (True, False), (False, True), (False, False),
], ids=["interactive", "stderr-redirected", "stdout-redirected", "both-redirected"])
def test_replay_result_line(project, original, result, terminal_stdout, terminal_stderr):
    program = [
        sys.executable, "-I", "-c",
        "import os, signal, sys\n"
        "sys.stdout.buffer.write(sys.stdin.buffer.read())\n"
        "sys.stdout.flush()\n"
        "sys.stderr.write('handler stderr\\n')\n"
        "sys.stderr.flush()\n"
        + {"success": "sys.exit(0)", "nonzero": "sys.exit(7)",
           "signal": "os.kill(os.getpid(), signal.SIGTERM)", "launch-failure": "sys.exit(0)"}[result],
    ]
    cwd = project.path / "recorded"
    cwd.mkdir()
    if original:
        project.write({"PostToolUse": [group("exec " + shlex.join(program))]})
    raw = event("captured input")
    with project.running_capture() as foreground:
        project.start(foreground)
        project.dispatch(project.wrapper(), raw, cwd=cwd)
        foreground.communicate(timeout=5)
        assert foreground.returncode == 0

    if result == "launch-failure":
        if original:
            cwd.rmdir()
        else:
            program = [str(cwd / "not-an-executable")]
    args = ["replay", "--original"] if original else ["replay", "--", *program]
    status, stdout, stderr = replay(project, args, terminal_stdout, terminal_stderr)

    if result == "launch-failure":
        assert status == 1 and stdout == b""
        assert stderr == (
            b"hooks: Could not start the replay command. "
            b"Check that the command and its working directory still exist.\n"
        )
    else:
        expected_status, detail = {
            "success": (0, "succeeded (exit 0)."),
            "nonzero": (7, "failed (exit 7)."),
            "signal": (-signal.SIGTERM, "failed (signal SIGTERM)."),
        }[result]
        expected_stderr = b"handler stderr\n"
        if terminal_stdout and terminal_stderr:
            label = "Original" if original else "Replacement"
            expected_stderr += f"{label} replay {detail}\n".encode()
        assert status == expected_status
        assert stdout == raw
        assert stderr == expected_stderr
    assert (project.case() / "event.json").read_bytes() == raw
