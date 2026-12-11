import errno
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys

import pytest

import hooks_replay as hr
from conftest import MODULE, event, group, until


@pytest.fixture
def local(project, monkeypatch):
    monkeypatch.chdir(project.path)
    monkeypatch.setenv("HOME", str(project.home))
    monkeypatch.setenv("HOOK_REPLAY_HOME", str(project.store))
    return project


def arm_local(project):
    root = hr.private_root(project.path)
    selection, = hr.inspect_selections(project.path, project.config)
    hr.store_directory(root, create=True, private_levels=2)
    with hr.lock(root / ".lock"):
        return hr.arm(root, project.path, selection, {})


def test_cancel_wins_before_claim(project):
    with project.running_capture() as foreground:
        project.start(foreground)
        wrapped = project.wrapper()
        refused = project.run("delete", project.case().name)
        assert refused.returncode == 1 and b"Cannot delete this case yet." in refused.stderr
        cancelled = project.run("cancel")
        assert cancelled.returncode == 0
        assert b"Cancelled before saving any hook input." in cancelled.stdout
        assert b"Original project hook configuration restored on disk." in cancelled.stdout
        foreground.communicate(timeout=5)
    forwarded = project.dispatch(wrapped, event())
    assert (forwarded.returncode, forwarded.stdout, forwarded.stderr) == (0, event(), b"")
    assert not (project.case() / "event.json").exists()
    assert not (project.case() / "result.json").exists()
    project.restored()


def test_claim_wins_before_cancel(project):
    with project.running_capture() as foreground:
        project.start(foreground)
        with subprocess.Popen(["/bin/sh", "-c", project.wrapper()], cwd=project.path, env=project.env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as wrapper:
            try:
                until(lambda: project.manifest()["capture"] == "claimed")
                cancelled = project.run("cancel")
                assert cancelled.returncode == 1 and b"It is too late to cancel." in cancelled.stderr
                assert wrapper.communicate(event(), timeout=5) == (event(), b"")
            finally:
                if wrapper.poll() is None:
                    wrapper.kill()
                    wrapper.communicate(timeout=5)
        foreground.communicate(timeout=5)
    assert (project.case() / "event.json").read_bytes() == event()
    project.restored()


def test_ctrl_c_cancels_foreground_and_restores(project):
    with project.running_capture() as foreground:
        project.start(foreground)
        foreground.send_signal(signal.SIGINT)
        output, error = foreground.communicate(timeout=5)
        assert foreground.returncode == 130 and not error
        assert b"Cancelled before saving any hook input." in output
        assert b"Original project hook configuration restored on disk." in output
    assert not (project.case() / "event.json").exists()
    project.restored()


@pytest.mark.parametrize("edit", ["bytes", "mode", "symlink", "missing"])
def test_restore_keeps_external_changes(project, edit):
    other = project.base / "other.json"
    with project.running_capture() as foreground:
        project.start(foreground)
        wrapped, armed = project.wrapper(), project.config.read_bytes()
        if edit == "bytes":
            project.config.write_bytes(armed + b" \n")
        elif edit == "mode":
            project.config.chmod(0o600)
        elif edit == "symlink":
            other.write_bytes(armed)
            project.config.unlink()
            project.config.symlink_to(other)
        else:
            project.config.unlink()
        delivered = project.dispatch(wrapped, event())
        assert (delivered.returncode, delivered.stdout, delivered.stderr) == (0, event(), b"")
        foreground.communicate(timeout=5)
        assert foreground.returncode == 1
    result = project.run("status")
    assert b"Saved input from one hook run.\n" in result.stdout
    assert b"Could not restore the original project hook configuration automatically.\n" in result.stdout
    assert f"Review the project hook configuration, then run `hooks recover {project.case().name}`.".encode() in result.stdout
    assert project.run("report").returncode == 0
    assert project.run("recover").returncode == 1
    assert project.run("delete", project.case().name).returncode == 1
    assert (project.case() / "original.json").read_bytes() == project.original
    assert (project.case() / "armed.json").read_bytes() == armed
    if edit == "bytes":
        assert project.config.read_bytes() == armed + b" \n"
    elif edit == "mode":
        assert project.config.read_bytes() == armed
        assert stat.S_IMODE(project.config.stat().st_mode) == 0o600
    elif edit == "symlink":
        assert project.config.is_symlink() and other.read_bytes() == armed
        project.config.unlink()
    else:
        assert not project.config.exists()
    project.config.write_bytes(project.original)
    project.config.chmod(0o640)
    result = project.run("recover")
    assert result.returncode == 0 and b"Original project hook configuration restored on disk." in result.stdout
    project.restored()


class Crash(BaseException):
    pass


@pytest.mark.parametrize("point", ["before_replace", "after_replace", "after_failed_state"])
def test_arm_crash_journal_recovers_without_rearm(local, monkeypatch, point):
    replace = hr.config_replace
    save = hr.save_manifest

    def point_of_failure(*args):
        if point != "before_replace":
            replace(*args)
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(hr, "config_replace", point_of_failure)
        with pytest.raises(Crash):
            arm_local(local)
    assert local.manifest()["capture"] == "prepared"
    if point == "before_replace":
        local.restored()
    else:
        assert local.wrapper().startswith(": hr-")
    if point == "after_failed_state":
        # A second crash can land after recovery marks the phase failed but
        # before the original configuration has been written back.
        with monkeypatch.context() as patch:
            def save_then_crash(*args, **kwargs):
                save(*args, **kwargs)
                raise Crash

            patch.setattr(hr, "save_manifest", save_then_crash)
            with pytest.raises(Crash):
                hr.main(["recover"])
        assert local.manifest()["capture"] == "failed"
        assert local.wrapper().startswith(": hr-")
    result = local.run("status" if point == "after_replace" else "recover")
    assert result.returncode == 0 and b"Could not get ready to save hook input." in result.stdout
    assert b"Original project hook configuration restored on disk." in result.stdout
    local.restored()
    assert not (local.case() / "event.json").exists()
    assert not (local.case() / "result.json").exists()


@pytest.mark.parametrize("point", ["before_replace", "after_replace"])
def test_restore_crash_journal_is_idempotent(local, monkeypatch, point):
    case, manifest = arm_local(local)
    replace = hr.config_replace

    def point_of_failure(*args):
        if point == "after_replace":
            replace(*args)
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(hr, "config_replace", point_of_failure)
        with pytest.raises(Crash), hr.lock(case.parent / ".lock"):
            hr.cancel_case(case, manifest)
    assert local.manifest()["capture"] == "cancelled"
    assert local.manifest()["restore"] == "pending"
    if point == "after_replace":
        local.restored()
    else:
        assert local.wrapper().startswith(": hr-")
    for _ in range(2):
        result = local.run("recover")
        assert result.returncode == 0 and b"Original project hook configuration restored on disk." in result.stdout
    local.restored()


def test_kill_after_input_saved_never_invents_result_or_retries(project):
    command = project.program("""\
import os, pathlib, sys, time
sys.stdin.buffer.read()
with open("audit", "a") as stream:
    stream.write("ran\\n")
for attempt in range(500):
    if pathlib.Path("release").exists():
        break
    time.sleep(0.01)
pathlib.Path("exited").touch()
""")
    project.write({"PostToolUse": [group(command)]})
    with project.running_capture() as foreground:
        project.start(foreground)
        with subprocess.Popen(["/bin/sh", "-c", project.wrapper()], cwd=project.path, env=project.env,
                              stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as wrapper:
            try:
                wrapper.stdin.write(event())
                wrapper.stdin.close()
                until(lambda: (project.path / "audit").exists())
                assert project.manifest()["capture"] == "input_saved"
                assert b"Saved input from one hook run. Waiting for the hook result." in project.run("status").stdout
                wrapper.kill()
                assert wrapper.wait(timeout=5) == -signal.SIGKILL
                assert project.run("recover").returncode == 0
            finally:
                (project.path / "release").touch()
                if wrapper.poll() is None:
                    wrapper.kill()
                    wrapper.wait(timeout=5)
        foreground.communicate(timeout=5)
    until(lambda: (project.path / "exited").exists())
    assert (project.path / "audit").read_text() == "ran\n"
    assert project.manifest()["capture"] == "incomplete"
    assert (project.case() / "event.json").read_bytes() == event()
    assert not (project.case() / "result.json").exists()
    assert project.run("report").returncode == 1
    assert project.run("replay", "--original").returncode == 1
    project.restored()


@pytest.mark.parametrize("name, how", [("event.json", errno.ENOSPC), ("result.json", errno.EACCES)])
def test_wrapper_storage_fault_keeps_child_result_and_input(local, name, how):
    command = "printf 'real stderr\\n' >&2; /bin/cat; exit 7"
    local.write({"PostToolUse": [group(command)]})
    case, _ = arm_local(local)
    code = f"""\
import sys
sys.path.insert(0, {str(MODULE.parent)!r})
import hooks_replay as hr
original_publish = hr.publish_private
def fail(path, *args, **kwargs):
    if path.name == {name!r}:
        raise OSError({how!r}, 'TEST_PRIVATE_ERROR')
    return original_publish(path, *args, **kwargs)
hr.publish_private = fail
sys.exit(hr.main())
"""
    result = subprocess.run([sys.executable, "-I", "-c", code, "_dispatch", str(case), command],
                            input=event(), capture_output=True, cwd=local.path, env=local.env, timeout=5)
    assert (result.returncode, result.stdout, result.stderr) == (7, event(), b"real stderr\n")
    assert b"The case is incomplete and cannot be replayed." in local.run("status").stdout
    assert not (case / "result.json").exists()
    assert (case / "event.json").exists() == (name == "result.json")
    assert local.run("report").returncode == 1
    local.restored()


def test_config_write_error_recovers_without_arming(local, monkeypatch):
    write = hr.write_exclusive

    def fail_config(path, *args, **kwargs):
        if path.parent == local.config.parent:
            raise PermissionError(errno.EACCES, "TEST_PRIVATE_ERROR")
        return write(path, *args, **kwargs)

    monkeypatch.setattr(hr, "write_exclusive", fail_config)
    with pytest.raises(hr.ReplayError, match="Could not update the project hook configuration"):
        arm_local(local)
    assert local.manifest()["capture"] == "failed"
    assert local.manifest()["restore"] == "restored"
    local.restored()


def test_restore_write_failure_can_be_recovered_after_permissions_return(local, monkeypatch):
    case, manifest = arm_local(local)
    armed = local.config.read_bytes()

    def denied(*args):
        raise PermissionError(errno.EACCES, "TEST_PRIVATE_ERROR")

    with monkeypatch.context() as patch:
        patch.setattr(hr, "config_replace", denied)
        with hr.lock(case.parent / ".lock"):
            hr.cancel_case(case, manifest)
    assert local.manifest()["capture"] == "cancelled"
    assert local.manifest()["restore"] == "needs_recovery"
    assert local.config.read_bytes() == armed
    assert local.run("recover").returncode == 0
    local.restored()


def test_corrupt_manifest_passes_through_with_no_wrapper_diagnostics(local):
    case, manifest = arm_local(local)
    wrapper = local.wrapper()
    del manifest["gid"]
    hr.publish_private(case / "case.json", hr.json_bytes(manifest), replace=True)
    invocation = local.dispatch(wrapper, event(), env={})
    assert (invocation.returncode, invocation.stdout, invocation.stderr) == (0, event(), b"")
    assert not (case / "event.json").exists()
    status = local.run("status")
    assert status.returncode == 1 and b"unsupported case manifest" in status.stderr
