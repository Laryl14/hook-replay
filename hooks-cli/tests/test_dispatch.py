import hashlib
import json
import os
import signal
import subprocess

import pytest

from conftest import event, group, read_until, until
from hooks_replay import CAPTURE_LIMIT


@pytest.mark.parametrize("outcome", ["exit 7", "kill -TERM $$", "kill -KILL $$"])
def test_stdout_stderr_status_and_stdin_parity(project, outcome):
    command = (
        r"""printf '{"systemMessage":"JSON_STDOUT_CANARY"}\n'; printf 'STDERR_CANARY\n' >&2; """
        r""" /usr/bin/shasum -a 256; """ + outcome
    )
    project.write({"PostToolUse": [group(command)]})
    raw = event("snowman ☃\nwith a quote '")
    direct = project.dispatch(command, raw)
    with project.running_capture() as foreground:
        project.start(foreground)
        wrapped = project.dispatch(project.wrapper(), raw, env={})
        foreground.communicate(timeout=5)
        assert foreground.returncode == 0
    expected = {
        "exit 7": 7, "kill -TERM $$": -signal.SIGTERM, "kill -KILL $$": -signal.SIGKILL,
    }[outcome]
    assert wrapped.returncode == direct.returncode == expected
    assert wrapped.stdout == direct.stdout
    assert wrapped.stderr == direct.stderr == b"STDERR_CANARY\n"
    assert hashlib.sha256(raw).hexdigest().encode() in wrapped.stdout
    assert (project.case() / "event.json").read_bytes() == raw
    assert json.loads((project.case() / "result.json").read_bytes())["returncode"] == expected
    project.restored()


@pytest.mark.parametrize("raw", [event(tool="LS"), event(event_name="PreToolUse"), b"not JSON\n"])
def test_nonmatching_dispatch_leaves_waiting_and_forwards(project, raw):
    with project.running_capture() as foreground:
        project.start(foreground)
        wrapper = project.wrapper()
        dispatched = project.dispatch(wrapper, raw)
        assert (dispatched.returncode, dispatched.stdout, dispatched.stderr) == (0, raw, b"")
        assert project.manifest()["capture"] == "waiting"
        assert not (project.case() / "event.json").exists()
        assert not (project.case() / "result.json").exists()
        matching = project.dispatch(wrapper, event())
        assert (matching.returncode, matching.stdout, matching.stderr) == (0, event(), b"")
        foreground.communicate(timeout=5)
    project.restored()


def test_two_independent_dispatch_processes_capture_once(project):
    command = project.program("""\
import hashlib, os, sys
raw = sys.stdin.buffer.read()
fd = os.open("audit", os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
os.write(fd, (hashlib.sha256(raw).hexdigest() + "\\n").encode())
os.close(fd)
sys.stdout.buffer.write(raw)
""")
    first, second = event("FIRST"), event("SECOND")
    project.write({"PostToolUse": [group(command)]})
    with project.running_capture() as foreground:
        project.start(foreground)
        wrapper = project.wrapper()
        with subprocess.Popen(["/bin/sh", "-c", wrapper], cwd=project.path, env=project.env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as one:
            try:
                until(lambda: project.manifest()["capture"] == "claimed")
                result = project.dispatch(wrapper, second, env={})
                assert (result.returncode, result.stdout, result.stderr) == (0, second, b"")
                assert project.manifest()["capture"] == "claimed"
                assert not (project.case() / "event.json").exists()
                assert one.communicate(first, timeout=5) == (first, b"")
                assert one.returncode == 0
            finally:
                if one.poll() is None:
                    one.kill()
                    one.communicate(timeout=5)
        foreground.communicate(timeout=5)
        assert foreground.returncode == 0
    assert (project.case() / "event.json").read_bytes() == first
    audit = (project.path / "audit").read_text().splitlines()
    assert audit == [hashlib.sha256(raw).hexdigest() for raw in (second, first)]
    project.restored()


def test_two_consent_processes_never_install_two_cases(project):
    with project.running_capture() as first, project.running_capture() as second:
        for process in (first, second):
            read_until(process, b"[Y/n]")
        project.start(first)
        output, error = second.communicate(b"Y\n", timeout=5)
        assert second.returncode == 0 and not error
        assert b"Finish or cancel this case before starting another." in output
        assert project.case().name.encode() in output
        assert project.run("cancel").returncode == 0
        first.communicate(timeout=5)
    project.restored()


def test_cached_wrapper_passes_through_after_explicit_delete(project):
    with project.running_capture() as foreground:
        project.start(foreground)
        wrapper, name = project.wrapper(), project.case().name
        assert project.run("cancel").returncode == 0
        foreground.communicate(timeout=5)
    assert project.run("delete", name).returncode == 0
    late = event("LATE")
    result = project.dispatch(wrapper, late, env={})
    assert (result.returncode, result.stdout, result.stderr) == (0, late, b"")
    assert project.case_paths() == []
    project.restored()


@pytest.mark.parametrize("extra, phase", [(0, "complete"), (1, "incomplete"), (1024 * 1024, "incomplete")])
def test_size_boundary_and_full_oversize_stream(project, extra, phase):
    command = "/usr/bin/shasum -a 256"
    project.write({"PostToolUse": [group(command)]})
    payload = event("X" * (CAPTURE_LIMIT + extra - len(event(""))))
    assert len(payload) == CAPTURE_LIMIT + extra
    with project.running_capture() as foreground:
        project.start(foreground)
        result = project.dispatch(project.wrapper(), payload, env={})
        assert result.returncode == 0
        assert result.stdout == hashlib.sha256(payload).hexdigest().encode() + b"  -\n"
        assert result.stderr == b""
        foreground.communicate(timeout=5)
    assert project.manifest()["capture"] == phase
    if extra:
        for name in ("event.json", "result.json"):
            assert not (project.case() / name).exists()
        assert project.manifest()["reason"] == "input_too_large"
        assert project.run("report").returncode == 1
        assert project.run("replay", "--original").returncode == 1
    else:
        assert (project.case() / "event.json").read_bytes() == payload
    project.restored()
