import json
import os
from pathlib import Path
import pty
import select
import shlex
import shutil
import subprocess
import sys
import time

import pytest

from conftest import read_until


REPO = Path(__file__).resolve().parents[2]
COMMANDS = ["python3 handler.py", "python3 quiet.py"]


@pytest.fixture
def demo_env(tmp_path):
    tmp = tmp_path.resolve()
    scratch = tmp / "tmp space's"
    scratch.mkdir()
    home = tmp / "home"
    home.mkdir()
    tools = tmp / "tools"
    tools.mkdir()
    (tools / "python3").symlink_to(sys.executable)
    older = tools / "hooks"
    older.write_text("#!/bin/sh\nprintf 'older hooks on PATH\\n'\n")
    older.chmod(0o700)
    return {"HOME": str(home), "PATH": f"{tools}:/usr/bin:/bin", "TERM": "dumb", "TMPDIR": str(scratch)}


@pytest.mark.parametrize("shell", [
    ("/bin/zsh", "-f", "-i"),
    ("/bin/bash", "-i"),
], ids=["zsh", "bash"])
@pytest.mark.parametrize("logical", [False, True], ids=["physical", "symlink"])
@pytest.mark.parametrize("mode", ["", " --cancel"], ids=["capture", "cancel"])
def test_source_demo_setup_at_interactive_prompt(tmp_path, shell, logical, mode, demo_env):
    tmp = tmp_path.resolve()
    if shell[0] == "/bin/bash":
        demo_env["TERM"] = "xterm-256color"
        if logical:
            demo_env["NO_COLOR"] = "1"
    color = demo_env["TERM"] != "dumb" and not demo_env.get("NO_COLOR")

    def styled(code, message):
        return f"\x1b[{code}m{message}\x1b[0m" if color else message

    link = tmp / "checkout link"
    link.symlink_to(REPO, target_is_directory=True)
    entry = link if logical else REPO

    pid, fd = pty.fork()
    if pid == 0:
        os.execve(shell[0], shell, demo_env)
    try:
        def run(command, marker, timeout=8):
            os.write(fd, (command + "\n").encode())
            seen = bytearray()
            deadline = time.monotonic() + timeout
            while marker not in seen:
                assert select.select([fd], [], [], max(0, deadline - time.monotonic()))[0]
                block = os.read(fd, 8192)
                assert block
                seen.extend(block)
            return bytes(seen).decode().replace("\r", "")

        def reject(command, message, cwd, trial=None, timeout=8):
            output = run(
                command + "\nprintf 'refused-%s\\n' $?; "
                "printf 'cwd-%s\\ntrial-%s:%s\\nstore-%s:%s\\ntemp-%s\\npath-%s\\n' "
                '"$PWD" "${trial+set}" "${trial-}" '
                '"${HOOK_REPLAY_HOME+set}" "${HOOK_REPLAY_HOME-}" "${_hooks_replay_demo_new_trial+set}" "$PATH"; '
                'test -f "${trial-}/before.json"; printf \'baseline-%s\\n\' $?; '
                "printf 'checked-%s\\n' done",
                b"\r\nchecked-done\r\n",
                timeout,
            )
            assert message.lower() in output.lower(), output
            assert f"refused-1\ncwd-{cwd}\n" in output, output
            if trial is None:
                assert "trial-:\nstore-:\ntemp-\n" in output, output
                assert f"path-{demo_env['PATH']}\n" in output, output
            else:
                assert f"trial-set:{trial}\nstore-set:{trial / 'cases'}\ntemp-\n" in output, output
                assert f"path-{trial / 'venv/bin'}:{demo_env['PATH']}\nbaseline-0\n" in output, output

        run(
            "stty -echo; cd -L -- " + shlex.quote(str(entry))
            + "; printf 'root-%s\\n' \"$PWD\"",
            ("root-" + str(entry) + "\r\n").encode(),
        )
        reject("source live-demo/setup.sh --bad", "Usage: source live-demo/setup.sh", entry)
        reject(
            "TMPDIR=" + shlex.quote(str(tmp / "missing")) + " source live-demo/setup.sh",
            "no such file or directory", entry,
        )
        output = run(
            f"hooks --help; source live-demo/setup.sh{mode}\nprintf 'ended-%s\\n' $?; "
            "printf 'project-%s\\nstore-%s\\ntemp-%s\\npath-%s\\n' "
            '"$PWD" "$HOOK_REPLAY_HOME" "${_hooks_replay_demo_new_trial+set}" "$PATH"; '
            "command -v hooks; hooks --help; printf 'ready-%s\\n' done",
            b"\r\nready-done\r\n",
            timeout=75,
        )
        assert "ended-0\n" in output, output
        launch = next(line for line in output.splitlines() if line.startswith("cd "))
        cd, path, and_, droid = shlex.split(launch)
        assert (cd, and_, droid) == ("cd", "&&", "droid")
        project = Path(path)
        assert project.parent.parent == Path(demo_env["TMPDIR"])
        config = (project / ".factory/hooks.json").read_bytes()
        assert (project.parent / "before.json").read_bytes() == config
        groups = json.loads(config)["PostToolUse"]
        assert [hook["command"] for g in groups if g["matcher"] == "Read" for hook in g["hooks"]] == COMMANDS
        assert f"project-{project}\nstore-{project.parent / 'cases'}\ntemp-\n" in output
        assert f"path-{project.parent / 'venv/bin'}:{demo_env['PATH']}\n" in output
        assert f"\n{project.parent / 'venv/bin/hooks'}\n" in output
        assert "older hooks on PATH" in output
        assert "save the input from the next matching hook run" in output
        assert not (project / "hooks").exists()
        if mode:
            prompt = (
                f"Use Read exactly once on {project / 'first.txt'}. "
                "Do not use any other inner tool. Reply only CANCEL_CHECK_DONE."
            )
        else:
            prompt = (
                f"In one Script call, await tools.Read for {project / 'first.txt'}, "
                f"then immediately await tools.Read for {project / 'second.txt'}. "
                "Do not retry or call any other inner tool. Reply only PAIR_DONE."
            )
        assert styled("1;36", "Installing Hooks Replay for this demo...") in output
        expected = "\n".join([
            styled("32", "Hooks Replay demo ready"), "",
            styled("1;36", "Droid launch command (run in a second terminal):"), launch, "",
            styled("1;36", "Test prompt:"), "", prompt, "",
        ])
        assert expected in output, output
        assert "Copy now." not in output
        assert "2. Helper:" not in output and "3. Droid:" not in output
        assert not (project.parent / "cases").exists()

        reject(
            "source " + shlex.quote(str(REPO / "live-demo/setup.sh")),
            "from the Hooks Replay repository root.", project, project.parent,
        )
        run("cd -L -- " + shlex.quote(str(entry)) + "; printf 'root-%s\\n' \"$PWD\"",
            ("root-" + str(entry) + "\r\n").encode())
        reject(
            "TMPDIR=" + shlex.quote(str(tmp / "missing")) + " source live-demo/setup.sh",
            "no such file or directory", entry, project.parent,
        )
        reject("source live-demo/setup.sh --bad", "Usage: source live-demo/setup.sh", entry, project.parent)
        # Inject a failure in the last cd, after the disposable copy is ready.
        run(
            "cd() { case \"$3\" in */hooks-demo.*/project) "
            "printf 'test: final cd failed\\n' >&2; return 1;; esac; builtin cd \"$@\"; }; "
            "printf 'injected-%s\\n' done",
            b"injected-done\r\n",
        )
        reject("source live-demo/setup.sh", "test: final cd failed", entry, project.parent, timeout=75)
    finally:
        try:
            os.close(fd)
        finally:
            os.waitpid(pid, 0)


@pytest.mark.parametrize("shell", ["/bin/zsh", "/bin/bash"])
def test_failed_package_install_preserves_helper_shell(demo_env, tmp_path, shell):
    checkout = tmp_path.resolve() / "failed-install checkout"
    shutil.copytree(REPO / "live-demo", checkout / "live-demo")
    package = checkout / "hooks-cli"
    (package / "src").mkdir(parents=True)
    shutil.copyfile(REPO / "hooks-cli/src/hooks_replay.py", package / "src/hooks_replay.py")
    (package / "pyproject.toml").write_text("[invalid\n")
    env = {**demo_env, "trial": "/previous/trial", "HOOK_REPLAY_HOME": "/previous/cases"}
    result = subprocess.run(
        [shell, "-c", 'source live-demo/setup.sh; setup_rc=$?; '
         'printf "%s\\n" "$setup_rc" "$PWD" "$PATH" "$trial" "$HOOK_REPLAY_HOME"; hooks --help'],
        cwd=checkout, env=env, capture_output=True, text=True, timeout=75, check=True,
    )
    assert "TOMLDecodeError" in result.stderr
    assert result.stdout.splitlines() == [
        "1", str(checkout), env["PATH"], env["trial"], env["HOOK_REPLAY_HOME"], "older hooks on PATH",
    ]


@pytest.mark.parametrize("choice", [1, 2])
def test_installed_cli_captures_and_replays_either_demo_hook(demo_env, choice):
    setup = subprocess.run(
        ["/bin/bash", "-c", 'source live-demo/setup.sh && printf "project=%s\\npath=%s\\n" "$PWD" "$PATH"'],
        cwd=REPO, env={**demo_env, "TERM": "xterm-256color"},
        capture_output=True, text=True, timeout=75, check=True,
    )
    assert "\x1b[" not in setup.stdout + setup.stderr
    values = dict(line.split("=", 1) for line in setup.stdout.splitlines()
                  if line.startswith(("project=", "path=")))
    project = Path(values["project"])
    store = project.parent / "cases"
    env = {**demo_env, "HOOK_REPLAY_HOME": str(store), "PATH": values["path"]}
    venv = project.parent / "venv"
    assert shutil.which("hooks", path=env["PATH"]) == str(venv / "bin/hooks")
    probe = subprocess.run(
        [venv / "bin/python", "-I", "-c",
         "import hooks_replay, importlib.metadata as m; "
         "print(hooks_replay.__file__); "
         "entry, = m.distribution('hooks-replay').entry_points.select(group='console_scripts', name='hooks'); "
         "print(entry.value)"],
        cwd=project, env=env, capture_output=True, text=True, timeout=8, check=True,
    )
    module, entry_point = probe.stdout.splitlines()
    assert Path(module).is_relative_to(venv) and "site-packages" in Path(module).parts
    assert Path(module).read_bytes() == (REPO / "hooks-cli/src/hooks_replay.py").read_bytes()
    assert entry_point == "hooks_replay:main"
    config = project / ".factory/hooks.json"
    original = config.read_bytes()
    mode = config.stat().st_mode
    raw = json.dumps({
        "hook_event_name": "PostToolUse", "tool_name": "Read",
        "tool_input": {"file_path": str(project / "first.txt")},
        "tool_response": (project / "first.txt").read_text(),
    }).encode()

    def run(command, data=None):
        return subprocess.run(command, cwd=project, env=env, input=data, capture_output=True, timeout=8)

    with subprocess.Popen(
        ["hooks", "capture"], cwd=project, env=env,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ) as helper:
        try:
            helper.stdin.write(f"{choice}\n\n".encode())
            helper.stdin.flush()
            output = read_until(helper, b"Waiting for the next file read.")
            assert b"1. python3 handler.py" in output and b"2. python3 quiet.py" in output
            hooks = json.loads(config.read_bytes())["PostToolUse"][0]["hooks"]
            selected = hooks[choice - 1]["command"]
            other = hooks[2 - choice]["command"]
            assert selected.startswith(": hr-") and other == COMMANDS[2 - choice]
            assert shlex.split(selected)[3:6] == [str(venv / "bin/python"), "-I", module]

            other_run = run(["/bin/sh", "-c", other], raw)
            assert other_run.returncode == choice - 1
            assert not list(store.glob("**/event.json"))

            live = run(["/bin/sh", "-c", selected], raw)
            assert live.returncode == 2 - choice and not live.stdout
            if choice == 1:
                assert b"TypeError" in live.stderr
            else:
                assert not live.stderr
            stdout, stderr = helper.communicate(timeout=8)
            assert helper.returncode == 0 and not stderr and b"Capture complete." in stdout
        finally:
            if helper.poll() is None:
                helper.kill()

    saved, = store.glob("**/event.json")
    assert saved.read_bytes() == raw and config.read_bytes() == original
    assert config.stat().st_mode == mode
    replay = run(["hooks", "replay", "--original"])
    assert (replay.returncode, replay.stdout, replay.stderr) == (live.returncode, live.stdout, live.stderr)
    fixed = run(["hooks", "replay", "--", "python3", "fixed.py"])
    assert fixed.returncode == 0 and not fixed.stderr
    assert json.loads(fixed.stdout) == {"systemMessage": "DEMO: processed inventory=FIRST_REPLAY_DUMMY"}
    assert saved.read_bytes() == raw
