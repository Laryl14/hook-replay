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
    ("/bin/bash", "--noprofile", "--norc", "-i"),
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

        run(
            "stty -echo; cd -L -- " + shlex.quote(str(entry))
            + "; printf 'root-%s\\n' \"$PWD\"",
            ("root-" + str(entry) + "\r\n").encode(),
        )
        output = run(
            "source live-demo/setup.sh\nprintf 'ended-%s\\n' $?; "
            "printf 'project-%s\\nstore-%s\\nready-%s\\n' \"$PWD\" \"$HOOK_REPLAY_HOME\" done",
            b"\r\nready-done\r\n",
        )
        assert "ended-0\n" in output, output
        launch = next(line for line in output.splitlines() if line.startswith("cd "))
        cd, path, and_, droid = shlex.split(launch)
        assert (cd, and_, droid) == ("cd", "&&", "droid")
        project = Path(path)
        assert project.parent.parent == scratch
        assert (project.parent / "before.json").read_bytes() == (project / ".factory/hooks.json").read_bytes()
        assert f"project-{project}\nstore-{project.parent / 'cases'}\n" in output
        assert output.count("Droid terminal (paste into its shell):") == 1
        assert "Reply only PAIR_DONE." in output

        refused = run(
            "source " + shlex.quote(str(REPO / "live-demo/setup.sh"))
            + "; printf 'refused-%s\\n' $?; printf 'cwd-%s\\n' \"$PWD\"",
            ("cwd-" + str(project) + "\r\n").encode(),
        )
        assert "from the Hooks Replay repository root." in refused
        assert "refused-1\n" in refused
    finally:
        try:
            os.close(fd)
        finally:
            os.waitpid(pid, 0)
