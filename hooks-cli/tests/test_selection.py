import json
import re

import pytest

from conftest import group, read_until


@pytest.mark.parametrize("groups, reason", [
    ([], b"found 0"),
    ([group("/bin/cat", matcher="Execute")], b"found 0"),
    ([group("/bin/cat", "/bin/true")], b"found 2"),
    ([group("/bin/cat"), group("/bin/true")], b"found 2"),
    ([group("/bin/cat"), group("/bin/true", matcher="*")], b"found 2"),
    ([group("/bin/cat"), group("/bin/true", matcher="")], b"found 2"),
    ([group("/bin/cat"), group("/bin/true", matcher=None)], b"found 2"),
    ([group("/bin/cat"), group("/bin/true", matcher="Read|Execute")], b"found 2"),
    ([group("/bin/cat"), group("/bin/true", matcher="Execute, Read")], b"found 2"),
    ([group("/bin/cat", matcher="Read|")], b"not a literal Read"),
    ([group("/bin/cat", matcher="*")], b"not a literal Read"),
    ([group("/bin/cat"), group("/bin/true", matcher="^Execute$")], b"unclassified matcher"),
    ([group(": hr-abcd; exec something")], b"already set up to save input"),
])
def test_selection_refusals(project, groups, reason):
    project.write({"PostToolUse": groups})
    result = project.run("capture", data=b"\n")
    assert result.returncode == 1
    assert b"requires exactly one matching PostToolUse/Read command" in result.stderr
    assert reason in result.stderr
    assert not result.stdout and not project.store.exists()
    project.restored()


@pytest.mark.parametrize("raw", [
    b'{// comment\n"PostToolUse":[]}', b'{"PostToolUse": [}',
    b'{"PostToolUse": [], "PostToolUse": []}', b'{"x": NaN}',
    b'\xef\xbb\xbf{}', b'{"value":"\xff"}',
])
def test_unsupported_json_is_not_written(project, raw):
    project.write(raw)
    result = project.run("capture", data=b"\n")
    assert result.returncode == 1 and b"unsupported JSON" in result.stderr
    assert not project.store.exists()
    project.restored()


@pytest.mark.parametrize("scope, source, wrapped", [
    ("project", "settings.local.json", True),
    ("project", "settings.json", True),
    ("user", "hooks.json", False),
    ("user", "hooks/hooks.json", False),
    ("user", "settings.json", True),
    ("ancestor", "hooks.json", False),
])
def test_known_overlay_refuses_even_duplicate_command(project, scope, source, wrapped):
    if scope == "ancestor":
        (project.base / ".git").mkdir()
        project.store = project.base.with_name(project.base.name + "-outside-store")
        project.env["HOOK_REPLAY_HOME"] = str(project.store)
    folder = {"project": project.path, "user": project.home, "ancestor": project.base}[scope]
    overlay = folder / ".factory" / source
    overlay.parent.mkdir(parents=True, exist_ok=True)
    data = {"PostToolUse": [group("/bin/cat")]}
    overlay.write_text(json.dumps({"hooks": data} if wrapped else data))
    result = project.run("capture", data=b"\n")
    assert result.returncode == 1 and b"known overlay or duplicate" in result.stderr
    assert not project.store.exists()
    project.restored()


def test_unrelated_overlay_does_not_prevent_selection(project):
    user = project.home / ".factory"
    user.mkdir()
    (user / "hooks.json").write_text(json.dumps({"PostToolUse": [group("/bin/cat", matcher="Execute|Edit")]}))
    with project.running_capture() as process:
        assert b"Runs after: Droid reads a file" in project.start(process)
        assert project.run("cancel").returncode == 0
        assert process.communicate(timeout=5)[1] == b""
    project.restored()


def test_edit_between_inspection_and_consent_is_not_overwritten(project):
    with project.running_capture() as process:
        read_until(process, b"Capture the next run of this hook? [Y/n]")
        project.write({"PostToolUse": [group("/bin/false")]})
        stdout, stderr = process.communicate(b"\n", timeout=5)
        assert process.returncode == 1 and b"changed after inspection" in stderr
        assert b"Project hook configuration updated." not in stdout
    assert project.case_paths() == []
    project.restored()


@pytest.mark.parametrize("consent", [b"\n", b"Y\n", b"y\n"])
def test_confirmation_changes_only_selected_command_bytes(project, consent):
    command = "printf 'droid\\n';\n/bin/cat # \x1b"
    raw = (b' \n{ "Stop":[], "PostToolUse": [ {"matcher":"Execute","hooks":'
           b'[{"type":"command","command":"exit 8"}]}, {"hooks": ['
           b' {"command": ' + json.dumps(command).encode() +
           b', "type":"command", "timeout":19, "onFailure":"continue"}], "matcher":"Read"} ] }\n')
    project.write(raw)
    with project.running_capture() as process:
        output = project.start(process, consent)
        assert output.startswith(
            b"Runs after: Droid reads a file\nCommand: printf 'droid\\n';\\n/bin/cat # \\x1b\n"
            b"Event: PostToolUse/Read\nCapture the next run of this hook? [Y/n]"
        )
        assert b"\\x1b" in output and b"\x1b" not in output
        name = re.search(rb"Case: (case-[0-9a-f]{12})", output)[1].decode()
        marker = re.search(
            rb"Project hook configuration updated\.\nBefore the next read, open /hooks .+ Effective "
            rb"and look for (hr-[0-9a-f]{12})\.", output
        )[1].decode()
        assert project.case().name == name
        wrapped = project.wrapper()
        assert wrapped.startswith(f": {marker}; exec '") and "' -I '" in wrapped
        assert project.config.read_bytes() == raw.replace(json.dumps(command).encode(),
                                                         json.dumps(wrapped).encode(), 1)
        assert project.run("cancel").returncode == 0
        process.communicate(timeout=5)
        assert process.returncode == 0
    project.restored()


@pytest.mark.parametrize("response", [b"N\n", b""])
def test_decline_or_eof_never_creates_a_store(project, response):
    result = project.run("capture", data=response)
    assert result.returncode == 0 and b"[Y/n]" in result.stdout
    assert not result.stderr and not project.store.exists()
    project.restored()
