import hashlib
import json
import os
import stat
import sys

import pytest

from conftest import event, group


def test_complete_case_replays_exact_bytes_in_recorded_cwd_and_report_is_private(project):
    command = project.program("""\
import hashlib, json, os, sys
raw = sys.stdin.buffer.read()
fd = os.open("audit", os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
os.write(fd, (hashlib.sha256(raw).hexdigest() + "\\n").encode())
os.close(fd)
print("PRIVATE_STDOUT")
print("PRIVATE_STDERR", file=sys.stderr)
print(json.loads(raw)["tool_response"]["content"])
""", name="COMMAND_CANARY.py")
    script = project.path / "COMMAND_CANARY.py"
    actual_cwd = project.path / "CWD_CANARY"
    actual_cwd.mkdir()
    script.rename(actual_cwd / script.name)
    (actual_cwd / "fixed.py").write_text("""\
import json, pathlib, sys
assert pathlib.Path.cwd().name == "CWD_CANARY"
assert sys.argv[1:] == ["literal argument", "$HOME;not a shell"]
key, separator, value = json.load(sys.stdin)["tool_response"].strip().partition("=")
assert key == "inventory" and separator
print(json.dumps({"inventory": value}))
""")
    project.write({"PostToolUse": [group(command)]})
    first = "EVENT_CANARY_FIRST"
    raw = event(f"inventory={first}\n")
    with project.running_capture() as foreground:
        project.start(foreground)
        native = project.dispatch(project.wrapper(), raw, cwd=actual_cwd)
        assert native.returncode == 1 and b"TypeError" in native.stderr and b"PRIVATE_STDOUT" in native.stdout
        foreground.communicate(timeout=5)
    case = project.case()
    assert project.manifest()["cwd"] == str(actual_cwd)
    assert project.manifest()["schema_version"] == 1
    assert project.manifest()["droid_version"] == {
        "version": "1.27.0", "source": str(project.version_path), "confirmed": False,
    }
    original = project.run("replay", case.name, "--original")
    assert (original.returncode, original.stdout, original.stderr) == (
        native.returncode, native.stdout, native.stderr,
    )
    fix = project.run("replay", "--", sys.executable, "-I", "fixed.py",
                      "literal argument", "$HOME;not a shell")
    assert fix.returncode == 0 and json.loads(fix.stdout) == {"inventory": first}
    assert (case / "event.json").read_bytes() == raw
    digest = hashlib.sha256(raw).hexdigest()
    assert (actual_cwd / "audit").read_text().splitlines() == [digest, digest]
    report = project.run("report")
    assert report.returncode == 0 and report.stderr == b""
    assert json.loads(report.stdout) == {
        "event": "PostToolUse", "tool": "Read",
        "droid_version": "1.27.0 (unconfirmed; helper's droid --version)",
        "invocations": 1, "exit_status": 1, "read_response_type": "str",
    }
    status = project.run("status")
    assert status.returncode == 0
    assert b"Saved input from one hook run.\nOriginal project hook configuration restored on disk.\n" in status.stdout
    for value in (first, "COMMAND_CANARY", "PATH_CANARY", "CWD_CANARY", "PRIVATE_STDOUT",
                  "PRIVATE_STDERR", digest, str(project.version_path), str(case), sys.executable):
        assert value.encode() not in status.stdout + status.stderr + report.stdout + report.stderr
    for path in (project.store, case.parent, case, *case.iterdir(), case.parent / ".lock"):
        mode = 0o700 if path.is_dir() else 0o600
        assert stat.S_IMODE(path.stat().st_mode) == mode and path.stat().st_uid == os.getuid()
    project.restored()


def test_default_store_is_private_and_canonical(project):
    del project.env["HOOK_REPLAY_HOME"]
    with project.running_capture() as foreground:
        project.start(foreground)
        assert project.run("cancel").returncode == 0
        foreground.communicate(timeout=5)
    key = hashlib.sha256(os.fsencode(project.config.resolve())).hexdigest()
    default = project.home / "Library" / "Application Support" / "hook-replay"
    case, = (default / key).glob("case-*")
    for path in (default, default / key, case):
        assert stat.S_IMODE(path.stat().st_mode) == 0o700
    assert stat.S_IMODE((case / "case.json").stat().st_mode) == 0o600
    assert not project.store.exists()
    project.restored()


@pytest.mark.parametrize("mode", ["symlink", "open-directory", "inside-project"])
def test_unsafe_store_refuses_without_config_edit(project, mode):
    if mode == "symlink":
        actual = project.base / "actual"
        actual.mkdir(mode=0o700)
        project.store.symlink_to(actual)
    elif mode == "open-directory":
        project.store.mkdir(mode=0o755)
    else:
        project.store = project.path / "store"
        project.env["HOOK_REPLAY_HOME"] = str(project.store)
    result = project.run("capture", data=b"\n")
    assert result.returncode == 1 and b"store" in result.stderr
    assert not project.case_paths()
    project.restored()


def test_symlinked_event_can_neither_be_reported_nor_replayed(project):
    with project.running_capture() as foreground:
        project.start(foreground)
        assert project.dispatch(project.wrapper(), event()).returncode == 0
        foreground.communicate(timeout=5)
    stored = project.case() / "event.json"
    original = project.base / "may-not-read"
    stored.rename(original)
    stored.symlink_to(original)
    for args in (("report",), ("replay", "--original")):
        result = project.run(*args)
        assert result.returncode == 1 and not result.stdout
    project.restored()


def test_fresh_cases_require_an_explicit_name_when_multiple_exist(project):
    names = []
    for _ in range(2):
        with project.running_capture() as foreground:
            project.start(foreground)
            names.append(next(path.parent.name for path in project.case_paths() if path.parent.name not in names))
            assert project.run("cancel", names[-1]).returncode == 0
            foreground.communicate(timeout=5)
    assert names[0] != names[1]
    assert b"multiple cases" in project.run("status").stderr
    assert project.run("status", names[0]).returncode == 0
    assert project.run("delete", names[0]).returncode == 0
    assert project.run("status").returncode == 0
