import json
import re

import pytest

from conftest import event, group, read_until


@pytest.mark.parametrize("groups, reason", [
    ([], b"no matching commands"),
    ([group("/bin/cat", matcher="Execute")], b"no matching commands"),
    ([group("/bin/cat", "/bin/cat")], b"duplicate command"),
    ([group("/bin/cat"), group("/bin/cat")], b"duplicate command"),
    ([group("/bin/cat"), group("/bin/true", matcher="*")], b"literal Read matcher"),
    ([group("/bin/cat"), group("/bin/true", matcher="")], b"literal Read matcher"),
    ([group("/bin/cat"), group("/bin/true", matcher=None)], b"literal Read matcher"),
    ([group("/bin/cat"), group("/bin/true", matcher="Read|Execute")], b"literal Read matcher"),
    ([group("/bin/cat"), group("/bin/true", matcher="Execute, Read")], b"literal Read matcher"),
    ([group("/bin/cat", matcher="Read|")], b"literal Read matcher"),
    ([group("/bin/cat", matcher="*")], b"literal Read matcher"),
    ([group("/bin/cat"), group("/bin/true", matcher="^Execute$")], b"unclassified matcher"),
    ([group(": hr-abcd; exec something")], b"already set up to save input"),
    ([group("/bin/cat", ": hr-abcd; exec something")], b"already set up to save input"),
])
def test_selection_refusals(project, groups, reason):
    project.write({"PostToolUse": groups})
    result = project.run("capture", data=b"\n")
    assert result.returncode == 1
    assert result.stderr.startswith(b"hooks: Capture cannot select a PostToolUse/Read hook:")
    assert reason in result.stderr
    assert not result.stdout and not project.store.exists()
    project.restored()


@pytest.mark.parametrize("separate_groups", [False, True])
@pytest.mark.parametrize("choice", [1, 2])
def test_choosing_one_hook_captures_and_replays_only_that_hook(project, separate_groups, choice):
    commands = ["printf 'first:'; /bin/cat", "printf 'second:'; /bin/cat"]
    groups = [group(cmd) for cmd in commands] if separate_groups else [group(*commands)]
    project.write({"PostToolUse": [group("/bin/false", matcher="Execute"), *groups]})
    selected, other = commands[choice - 1], commands[2 - choice]
    raw, other_raw = event("selected"), event("other")

    with project.running_capture() as process:
        output = project.start(process, f"{choice}\n\n".encode())
        assert output.startswith(
            b"Available PostToolUse/Read hooks:\n  1. printf 'first:'; /bin/cat\n"
            b"  2. printf 'second:'; /bin/cat\nChoose a hook by number (Enter to cancel): "
            + f"Temporarily wrap {selected} to capture its next Read invocation? [Y/n] ".encode()
        )
        assert b"Only the chosen hook should show the marker." in output
        wrapped = project.wrapper()
        assert project.config.read_bytes() == project.original.replace(
            json.dumps(selected).encode(), json.dumps(wrapped).encode(), 1
        )
        assert project.manifest()["command"] == selected

        another = project.run("capture", data=b"1\n\n")
        assert another.returncode == 0 and b"Finish or cancel this case" in another.stdout
        assert len(project.case_paths()) == 1
        untouched = project.dispatch(other, other_raw)
        assert (untouched.returncode, untouched.stdout, untouched.stderr) == (
            0, (b"second:" if choice == 1 else b"first:") + other_raw, b""
        )
        assert project.manifest()["capture"] == "waiting"
        saved = project.case() / "event.json"
        assert not saved.exists()

        delivered = project.dispatch(wrapped, raw)
        expected = (b"first:" if choice == 1 else b"second:") + raw
        assert (delivered.returncode, delivered.stdout, delivered.stderr) == (0, expected, b"")
        stdout, stderr = process.communicate(timeout=5)
        assert process.returncode == 0 and not stderr and b"Capture complete." in stdout

    project.restored()
    assert saved.read_bytes() == raw
    replay = project.run("replay", "--original")
    assert (replay.returncode, replay.stdout, replay.stderr) == (0, expected, b"")
    assert saved.read_bytes() == raw


@pytest.mark.parametrize("response", [b"", b"\n", b"2\n", b"2\nN\n"])
def test_leaving_picker_or_confirmation_does_not_arm(project, response):
    project.write({"PostToolUse": [group("/bin/cat", "/bin/true")]})
    result = project.run("capture", data=response)
    assert result.returncode == 0 and not result.stderr
    assert b"Choose a hook by number" in result.stdout
    assert (b"Temporarily wrap" in result.stdout) == response.startswith(b"2")
    assert not project.store.exists()
    project.restored()


def test_picker_retries_invalid_numbers_and_escapes_controls(project):
    project.write({"PostToolUse": [group("printf FIRST\n# \x1b[2J", "/bin/true")]})
    result = project.run("capture", data=b"wat\n0\n3\n2\nN\n")
    assert result.returncode == 0 and not result.stderr
    assert b"  1. printf FIRST\\n# \\x1b[2J\n" in result.stdout and b"\x1b" not in result.stdout
    assert result.stdout.count(b"Enter a number from 1 to 2.") == 3
    assert result.stdout.endswith(b"Temporarily wrap /bin/true to capture its next Read invocation? [Y/n] ")
    assert not project.store.exists()
    project.restored()


@pytest.mark.parametrize("during_picker", [True, False])
def test_config_edits_while_choosing_or_confirming_do_not_arm(project, during_picker):
    project.write({"PostToolUse": [group("/bin/cat", "/bin/true")]})
    with project.running_capture() as process:
        read_until(process, b"Choose a hook by number")
        if during_picker:
            # Number 2 now refers to a different entry.
            project.write({"PostToolUse": [group("/bin/true", "/bin/cat")]})
        process.stdin.write(b"2\n")
        process.stdin.flush()
        read_until(process, b"Temporarily wrap /bin/true to capture its next Read invocation? [Y/n]")
        if not during_picker:
            # Even an edit to the unselected entry invalidates the inspected snapshot.
            project.write({"PostToolUse": [group("/bin/false", "/bin/true")]})
        stdout, stderr = process.communicate(b"\n", timeout=5)
        assert process.returncode == 1 and b"changed after inspection" in stderr
        assert b"Project hook configuration updated." not in stdout
    assert project.case_paths() == []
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
        assert b"Temporarily wrap /bin/cat" in project.start(process)
        assert project.run("cancel").returncode == 0
        assert process.communicate(timeout=5)[1] == b""
    project.restored()


def test_edit_between_inspection_and_consent_is_not_overwritten(project):
    with project.running_capture() as process:
        read_until(process, b"Temporarily wrap /bin/cat to capture its next Read invocation? [Y/n]")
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
            b"Temporarily wrap printf 'droid\\n';\\n/bin/cat # \\x1b to capture its next Read invocation? [Y/n] "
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
    assert result.returncode == 0
    assert result.stdout == b"Temporarily wrap /bin/cat to capture its next Read invocation? [Y/n] "
    assert not result.stderr and not project.store.exists()
    project.restored()
