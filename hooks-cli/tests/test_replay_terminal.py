from pathlib import Path
import shlex
import signal
import sys

import pytest

from conftest import event, group, run_with_terminals


def test_replay_help_describes_both_forms_without_a_case(project):
    result = project.run("replay", "--help")

    assert result.returncode == 0
    assert result.stderr == b""
    help_text = " ".join(result.stdout.decode().split())
    assert "replay [case] --original" in help_text
    assert "replay [case] -- <program> [args...]" in help_text
    assert "omit only if the project has exactly one case" in help_text
    assert "Everything after -- is passed as the replacement program and its arguments" in help_text
    assert "hooks replay --original" in help_text
    assert "hooks replay case-0123456789ab -- python3 fixed.py" in help_text


def test_demo_replay_prints_a_concise_hook_reply(project):
    demo = Path(__file__).resolve().parents[2] / "live-demo"
    (project.path / "fixed.py").write_bytes((demo / "fixed.py").read_bytes())
    project.env["TERM"] = "dumb"
    raw = event("inventory=FIRST_REPLAY_DUMMY\n")
    with project.running_capture() as foreground:
        project.start(foreground)
        assert project.dispatch(project.wrapper(), raw).returncode == 0
        foreground.communicate(timeout=5)

    args = ["replay", "--", sys.executable, "fixed.py"]
    response = b'{"systemMessage": "Processed inventory: FIRST_REPLAY_DUMMY"}\n'
    assert run_with_terminals(project, args, True, True) == (
        0, response,
        b"Replacement replay: using saved input offline.\n"
        b"\nReplacement replay succeeded (exit 0).\n",
    )
    for terminal_stdout, terminal_stderr in ((True, False), (False, True), (False, False)):
        assert run_with_terminals(project, args, terminal_stdout, terminal_stderr) == (0, response, b"")
    assert (project.case() / "event.json").read_bytes() == raw


@pytest.mark.parametrize("original", [True, False], ids=["original", "replacement"])
@pytest.mark.parametrize("result", ["success", "nonzero", "signal", "launch-failure"])
@pytest.mark.parametrize("terminal_stdout, terminal_stderr", [
    (True, True), (True, False), (False, True), (False, False),
], ids=["interactive", "stderr-redirected", "stdout-redirected", "both-redirected"])
def test_replay_presentation_preserves_child_streams(project, original, result, terminal_stdout, terminal_stderr):
    project.env["TERM"] = "xterm-256color"
    program = [
        sys.executable, "-I", "-c",
        "import os, signal, sys\n"
        "sys.stdout.buffer.write(sys.stdin.buffer.read())\n"
        "sys.stdout.flush()\n"
        "sys.stderr.write('handler stderr')\n"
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
    status, stdout, stderr = run_with_terminals(project, args, terminal_stdout, terminal_stderr)
    interactive = terminal_stdout and terminal_stderr
    label = "Original" if original else "Replacement"
    start = f"\x1b[1;36m{label} replay: using saved input offline.\x1b[0m\n".encode() if interactive else b""

    if result == "launch-failure":
        assert status == 1 and stdout == b""
        error = (b"hooks: Could not start the replay command. "
                 b"Check that the command and its working directory still exist.")
        if terminal_stderr:
            error = b"\x1b[31m" + error + b"\x1b[0m"
        assert stderr == start + error + b"\n"
    else:
        expected_status, detail = {
            "success": (0, "succeeded (exit 0)."),
            "nonzero": (7, "failed (exit 7)."),
            "signal": (-signal.SIGTERM, "failed (signal SIGTERM)."),
        }[result]
        expected_stderr = start + b"handler stderr"
        if interactive:
            color = 31 if expected_status else 32
            expected_stderr += f"\n\x1b[{color}m{label} replay {detail}\x1b[0m\n".encode()
        assert status == expected_status
        assert stdout == raw
        assert stderr == expected_stderr
    assert (project.case() / "event.json").read_bytes() == raw
