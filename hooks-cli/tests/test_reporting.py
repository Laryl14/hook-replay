import hashlib
import json
import os
import re
import signal
import stat
import subprocess
import sys

import pytest

from conftest import event, group, read_until, run_with_terminals


def exported_json_block(output, title):
    _, body = output.split(f"\n### {title}\n\n```json\n".encode(), 1)
    return body.split(b"\n```\n", 1)[0]


def test_failing_case_exports_exact_replay_and_plain_reports_stay_private(project):
    project.env["TERM"] = "dumb"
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
    first = "EVENT_CANARY_FIRST café\n```\n# not a heading"
    raw = b" \n" + json.dumps({
        **json.loads(event(f"inventory={first}\n")),
        "session_id": "SESSION_CANARY",
        "message_id": "MESSAGE_CANARY",
        "transcript_path": "TRANSCRIPT_CANARY",
        "client": "CLIENT_CANARY",
    }, ensure_ascii=False, indent=2).encode() + b"\r\n"
    project.env["DROID_CLIENT"] = "ENVIRONMENT_CANARY"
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
    code, human, error = run_with_terminals(project, ["report", case.name], True, False)
    assert code == 0 and not error
    assert human == (
        b"Hook capture report\n"
        b"  Hook              PostToolUse / Read\n"
        b"  Runs saved        1\n"
        b"  Original result   Failed (exit 1)\n"
        b"  Response type     Text\n"
        b"  Droid version     1.27.0 (unconfirmed; helper's droid --version)\n"
    )
    project.env.update(TERM="xterm-256color", NO_COLOR="")
    code, colored, error = run_with_terminals(project, ["report", case.name], True, False)
    assert code == 0 and not error
    assert colored.startswith(b"\x1b[1;36mHook capture report\x1b[0m\n")
    assert b"\x1b[1;36mOriginal result   \x1b[0m\x1b[31mFailed (exit 1)\x1b[0m\n" in colored
    assert re.sub(rb"\x1b\[[0-9;]+m", b"", colored) == human
    assert run_with_terminals(project, ["report", "--json", case.name], True, True) == (
        0, report.stdout, b"",
    )
    assert run_with_terminals(project, ["report"], False, True) == (0, report.stdout, b"")
    exported = project.run("report", "--export")
    assert exported.returncode == 0 and not exported.stderr
    assert b"\x1b[" not in exported.stdout
    export_args = ["report", case.name, "--export"]
    assert run_with_terminals(project, export_args, False, True) == (
        0, exported.stdout, b"",
    )
    code, colored_export, error = run_with_terminals(project, export_args, True, True)
    assert code == 0 and not error
    assert colored_export.startswith(b"\x1b[1;36m# Hooks Replay engineering handoff\x1b[0m\n")
    assert b"\x1b[33m**Sensitive:**\x1b[0m" in colored_export
    assert b"Original hook process outcome: \x1b[31mExit 1\x1b[0m\n" in colored_export
    assert re.sub(rb"\x1b\[[0-9;]+m", b"", colored_export) == exported.stdout
    for line in (
        "# Hooks Replay engineering handoff", "## Recorded by Hooks Replay", "## Complete before sending",
        "## Reproduce the recorded run (unredacted)", f"- Case: `{case.name}`",
        "- Hook: `PostToolUse/Read`", "- Capture state: `complete`",
        "- On-disk restoration state: `restored`", "- Original hook process outcome: Exit 1",
        "- Read response type: Text (`str`)",
        "- Droid version probe at capture: 1.27.0 (unconfirmed; helper's droid --version)",
        "- Surface that initiated the Read (operator-reported; CLI, desktop, web, IDE, headless, or other): Unknown",
        "- Client name and version (operator-reported): Unknown",
        "- Confirmed Droid runtime version (operator-reported): Unknown",
        "- Expected behavior in Droid:", "- Observed behavior in Droid:",
        "- Steps to reproduce in the originating client:", "- Impact and frequency:",
        "- Reviewed traceback or runtime log excerpt (optional):",
    ):
        assert line.encode() in exported.stdout.splitlines()
    assert f"`hooks replay {case.name} --original`".encode() in exported.stdout
    context = json.loads(exported_json_block(exported.stdout, "Original hook command and working directory"))
    assert context == {"command": command, "cwd": str(actual_cwd)}
    exported_input = exported_json_block(exported.stdout, "Captured hook input (stdin)")
    assert exported_input == raw
    assert (actual_cwd / "audit").read_text().splitlines() == [digest, digest]
    assert (case / "event.json").read_bytes() == raw
    handoff_replay = project.dispatch(context["command"], exported_input, cwd=context["cwd"])
    assert (handoff_replay.returncode, handoff_replay.stdout, handoff_replay.stderr) == (
        native.returncode, native.stdout, native.stderr,
    )
    status = project.run("status")
    assert status.returncode == 0
    assert b"Saved input from one hook run.\nOriginal project hook configuration restored on disk.\n" in status.stdout
    code, colored, error = run_with_terminals(project, ["status"], True, False)
    assert code == 0 and not error
    assert colored == (
        b"\x1b[1;36mCase:\x1b[0m " + case.name.encode() + b"\n"
        b"\x1b[32mSaved input from one hook run.\x1b[0m\n"
        b"\x1b[32mOriginal project hook configuration restored on disk.\x1b[0m\n"
    )
    for term, no_color in [("dumb", ""), ("xterm-256color", "1")]:
        project.env.update(TERM=term, NO_COLOR=no_color)
        assert run_with_terminals(project, ["status"], True, True) == (0, status.stdout, b"")
        assert run_with_terminals(project, ["report"], True, True) == (0, human, b"")
        assert run_with_terminals(project, export_args, True, True) == (0, exported.stdout, b"")
    plain_reports = status.stdout + status.stderr + report.stdout + human
    for value in ("EVENT_CANARY_FIRST", "COMMAND_CANARY", "PATH_CANARY", "CWD_CANARY",
                  "SESSION_CANARY", "MESSAGE_CANARY", "TRANSCRIPT_CANARY", "CLIENT_CANARY", sys.executable):
        assert value.encode() not in plain_reports
    for value in ("PRIVATE_STDOUT", "PRIVATE_STDERR", "ENVIRONMENT_CANARY", digest,
                  str(project.version_path), str(case)):
        assert value.encode() not in plain_reports + exported.stdout
    assert case.name.encode() not in human + report.stdout
    for path in (project.store, case.parent, case, *case.iterdir(), case.parent / ".lock"):
        mode = 0o700 if path.is_dir() else 0o600
        assert stat.S_IMODE(path.stat().st_mode) == mode and path.stat().st_uid == os.getuid()
    project.restored()


@pytest.mark.parametrize(("command", "returncode", "result", "exit_status"), [
    ("exit 0", 0, "Succeeded (exit 0)", 0),
    ("kill -TERM $$", -signal.SIGTERM, "Failed (signal SIGTERM)", "signal SIGTERM"),
])
def test_report_explains_success_and_signal_without_a_version(project, command, returncode, result, exit_status):
    project.env["TERM"] = "dumb"
    project.version_path.unlink()
    project.write({"PostToolUse": [group(command)]})
    with project.running_capture() as foreground:
        project.start(foreground)
        live = project.dispatch(project.wrapper(), event({"private": "REPORT_DATA_CANARY"}))
        assert live.returncode == returncode, live.stderr
        foreground.communicate(timeout=5)
        assert foreground.returncode == 0
    code, output, error = run_with_terminals(project, ["report"], True, True)
    assert code == 0 and not error
    assert f"Original result   {result}\n".encode() in output
    assert b"Response type     Object\n" in output
    assert b"Droid version     unknown (unconfirmed; droid --version unavailable)\n" in output
    assert b"REPORT_DATA_CANARY" not in output
    piped = project.run("report")
    assert piped.returncode == 0 and not piped.stderr
    fields = json.loads(piped.stdout)
    assert fields["exit_status"] == exit_status and fields["read_response_type"] == "dict"
    assert fields["droid_version"] == "unknown (unconfirmed; droid --version unavailable)"

    exported = project.run("report", "--export")
    assert exported.returncode == 0 and not exported.stderr
    expected_outcome = "Exit 0" if returncode == 0 else "signal SIGTERM"
    assert f"- Original hook process outcome: {expected_outcome}\n".encode() in exported.stdout
    assert b"- Droid version probe at capture: unknown (unconfirmed; droid --version unavailable)" in exported.stdout
    project.env.update(TERM="xterm-256color", NO_COLOR="")
    code, colored, error = run_with_terminals(project, ["report", "--export"], True, False)
    style = "32" if returncode == 0 else "31"
    assert code == 0 and not error
    assert f"\x1b[{style}m{expected_outcome}\x1b[0m\n".encode() in colored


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


def test_only_export_can_report_when_the_event_is_symlinked(project):
    with project.running_capture() as foreground:
        project.start(foreground)
        assert project.dispatch(project.wrapper(), event("SYMLINK_INPUT_CANARY")).returncode == 0
        foreground.communicate(timeout=5)
    stored = project.case() / "event.json"
    original = project.base / "may-not-read"
    stored.rename(original)
    stored.symlink_to(original)
    for args in (("report",), ("replay", "--original")):
        result = project.run(*args)
        assert result.returncode == 1 and not result.stdout
    export = project.run("report", "--export")
    assert export.returncode == 0 and not export.stderr
    assert b"- Original hook process outcome: Exit 0" in export.stdout
    assert b"### Captured hook input (stdin)\n\nUnavailable" in export.stdout
    assert b"SYMLINK_INPUT_CANARY" not in export.stdout
    project.restored()


def test_export_works_before_a_result_and_does_not_modify_the_case(project):
    with project.running_capture() as foreground:
        project.start(foreground)
        armed = project.config.read_bytes()
        waiting = project.run("report", "--export")
        assert waiting.returncode == 0 and not waiting.stderr
        assert b"- Capture state: `waiting`" in waiting.stdout
        assert b"- On-disk restoration state: `pending`" in waiting.stdout
        assert b"- Original hook process outcome: Unavailable" in waiting.stdout
        assert b"### Captured hook input (stdin)\n\nUnavailable" in waiting.stdout
        assert project.config.read_bytes() == armed
        assert project.run("cancel").returncode == 0
        foreground.communicate(timeout=5)

    case = project.case()
    lockfile = case.parent / ".lock"
    lockfile.unlink()
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in case.iterdir()}
    cancelled = project.run("report", "--export")
    assert cancelled.returncode == 0 and not cancelled.stderr
    assert b"- Capture state: `cancelled`" in cancelled.stdout
    assert b"- On-disk restoration state: `restored`" in cancelled.stdout
    assert b"- Original hook process outcome: Unavailable" in cancelled.stdout
    assert b"- Read response type: Unavailable" in cancelled.stdout
    assert b"### Captured hook input (stdin)\n\nUnavailable" in cancelled.stdout
    assert "event.json" not in before and "result.json" not in before
    assert not lockfile.exists()
    assert {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in case.iterdir()} == before
    project.restored()


def test_export_includes_saved_input_while_the_hook_is_running(project):
    raw = event("pending result")
    project.write({"PostToolUse": [group("exec /bin/sleep 30")]})
    with project.running_capture() as foreground:
        project.start(foreground)
        with subprocess.Popen(["/bin/sh", "-c", project.wrapper()], stdin=subprocess.PIPE,
                              cwd=project.path, env=project.env, start_new_session=True) as dispatch:
            try:
                with dispatch.stdin as stdin:
                    stdin.write(raw)
                read_until(foreground, b"Waiting for the hook result.")
                case = project.case()
                manifest = case / "case.json"
                before = manifest.read_bytes()
                exported = project.run("report", "--export")
                assert exported.returncode == 0 and not exported.stderr
                assert b"- Capture state: `input_saved`" in exported.stdout
                assert b"- Original hook process outcome: Unavailable" in exported.stdout
                assert b"- Read response type: Text (`str`)" in exported.stdout
                assert exported_json_block(exported.stdout, "Captured hook input (stdin)") == raw
                assert manifest.read_bytes() == before and not (case / "result.json").exists()
            finally:
                if dispatch.poll() is None:
                    os.killpg(dispatch.pid, signal.SIGTERM)
                dispatch.wait(timeout=5)
    project.restored()


def test_export_does_not_truncate_input_or_include_oversized_case_files(project):
    limit = 8 * 1024 * 1024
    raw = event("X" * (limit - len(event(""))))
    with project.running_capture() as foreground:
        project.start(foreground)
        assert project.dispatch(project.wrapper(), raw).returncode == 0
        foreground.communicate(timeout=5)
    exported = project.run("report", "--export")
    assert exported.returncode == 0 and not exported.stderr
    assert exported_json_block(exported.stdout, "Captured hook input (stdin)") == raw

    with (project.case() / "event.json").open("ab") as stored:
        stored.write(b" ")
    exported = project.run("report", "--export")
    assert exported.returncode == 0 and not exported.stderr
    assert b"### Captured hook input (stdin)\n\nUnavailable" in exported.stdout
    assert b"XXXXXXXX" not in exported.stdout


def test_export_preserves_the_reason_and_does_not_recover(project):
    with project.running_capture() as foreground:
        project.start(foreground)
        assert project.run("cancel").returncode == 0
        foreground.communicate(timeout=5)
    path = project.case() / "case.json"
    recorded = {
        **project.manifest(), "capture": "incomplete", "reason": "input_too_large", "restore": "needs_recovery",
    }
    path.write_text(json.dumps(recorded))
    before = path.read_bytes()
    exported = project.run("report", "--export")
    assert exported.returncode == 0 and not exported.stderr
    assert b"- Capture state: `incomplete`" in exported.stdout
    assert b"- Capture reason: `input_too_large`. Hook input exceeded the 8 MiB capture limit." in exported.stdout
    assert b"- On-disk restoration state: `needs_recovery`" in exported.stdout
    assert b"- Original hook process outcome: Unavailable" in exported.stdout
    assert b"### Captured hook input (stdin)\n\nUnavailable" in exported.stdout
    assert path.read_bytes() == before
    project.restored()


def test_export_rejects_json_and_requires_a_case(project):
    conflict = project.run("report", "--export", "--json")
    assert conflict.returncode == 2 and not conflict.stdout
    assert b"not allowed with argument" in conflict.stderr
    absent = project.run("report", "--export")
    assert absent.returncode == 1 and not absent.stdout
    assert b"No cases for this project" in absent.stderr
    assert not project.store.exists()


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
    implicit = project.run("report", "--export")
    assert implicit.returncode == 1 and not implicit.stdout and b"multiple cases" in implicit.stderr
    explicit = project.run("report", names[1], "--export")
    assert explicit.returncode == 0 and not explicit.stderr
    assert b"- Capture state: `cancelled`" in explicit.stdout
    assert f"- Case: `{names[1]}`".encode() in explicit.stdout
    assert names[0].encode() not in explicit.stdout
    assert project.run("status", names[0]).returncode == 0
    assert project.run("delete", names[0]).returncode == 0
    assert project.run("status").returncode == 0
