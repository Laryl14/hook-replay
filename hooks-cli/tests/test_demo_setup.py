import os
from pathlib import Path
import pty
import select
import shlex
import time

import pytest


REPO = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("shell", [
    ("/bin/zsh", "-f", "-i"),
    ("/bin/bash", "-i"),
], ids=["zsh", "bash"])
@pytest.mark.parametrize("logical", [False, True], ids=["physical", "symlink"])
def test_source_demo_setup_at_interactive_prompt(tmp_path, shell, logical):
    tmp = tmp_path.resolve()
    link = tmp / "checkout link"
    link.symlink_to(REPO, target_is_directory=True)
    entry = link if logical else REPO
    scratch = tmp / "tmp space's"
    scratch.mkdir()
    home = tmp / "home"
    home.mkdir()
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "TERM": "dumb", "TMPDIR": str(scratch)}

    pid, fd = pty.fork()
    if pid == 0:
        os.execve(shell[0], shell, env)
    try:
        def run(command, marker):
            os.write(fd, (command + "\n").encode())
            seen = bytearray()
            deadline = time.monotonic() + 8
            while marker not in seen:
                assert select.select([fd], [], [], max(0, deadline - time.monotonic()))[0]
                block = os.read(fd, 8192)
                assert block
                seen.extend(block)
            return bytes(seen).decode().replace("\r", "")

        def reject(command, message, cwd, trial=None):
            output = run(
                command + "\nprintf 'refused-%s\\n' $?; "
                "printf 'cwd-%s\\ntrial-%s:%s\\nstore-%s:%s\\ntemp-%s\\n' "
                '"$PWD" "${trial+set}" "${trial-}" '
                '"${HOOK_REPLAY_HOME+set}" "${HOOK_REPLAY_HOME-}" "${_hooks_replay_demo_new_trial+set}"; '
                'test -f "${trial-}/before.json"; printf \'baseline-%s\\n\' $?; '
                "printf 'checked-%s\\n' done",
                b"\r\nchecked-done\r\n",
            )
            assert message.lower() in output.lower(), output
            assert f"refused-1\ncwd-{cwd}\n" in output, output
            if trial is None:
                assert "trial-:\nstore-:\ntemp-\n" in output, output
            else:
                assert f"trial-set:{trial}\nstore-set:{trial / 'cases'}\ntemp-\nbaseline-0\n" in output, output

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
            "source live-demo/setup.sh\nprintf 'ended-%s\\n' $?; "
            "printf 'project-%s\\nstore-%s\\ntemp-%s\\nready-%s\\n' "
            '"$PWD" "$HOOK_REPLAY_HOME" "${_hooks_replay_demo_new_trial+set}" done',
            b"\r\nready-done\r\n",
        )
        assert "ended-0\n" in output, output
        launch = next(line for line in output.splitlines() if line.startswith("cd "))
        cd, path, and_, droid = shlex.split(launch)
        assert (cd, and_, droid) == ("cd", "&&", "droid")
        project = Path(path)
        assert project.parent.parent == scratch
        assert (project.parent / "before.json").read_bytes() == (project / ".factory/hooks.json").read_bytes()
        assert f"project-{project}\nstore-{project.parent / 'cases'}\ntemp-\n" in output
        assert output.count("Droid terminal (paste into its shell):") == 1
        assert "Reply only PAIR_DONE." in output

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
        reject("source live-demo/setup.sh", "test: final cd failed", entry, project.parent)
    finally:
        try:
            os.close(fd)
        finally:
            os.waitpid(pid, 0)
