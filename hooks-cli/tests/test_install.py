import os
from pathlib import Path
import shutil
import subprocess
import venv

from conftest import MODULE, event


def test_clean_install_entrypoint_and_wrapper_with_empty_environment(project, tmp_path):
    source = MODULE.parents[1]
    clean = tmp_path / "source"
    (clean / "src").mkdir(parents=True)
    shutil.copyfile(source / "pyproject.toml", clean / "pyproject.toml")
    shutil.copyfile(MODULE, clean / "src" / MODULE.name)
    target = tmp_path / "venv"
    venv.EnvBuilder(with_pip=True).create(target)
    python = target / "bin" / "python"
    subprocess.run([python, "-m", "pip", "install", "--disable-pip-version-check", clean],
                   check=True, capture_output=True, timeout=60)
    links = tmp_path / "pathbin"
    links.mkdir()
    (links / "hooks").symlink_to(target / "bin" / "hooks")
    project.env["PATH"] = f"{links}:{project.env['PATH']}"
    project.cli = ["hooks"]
    elsewhere = subprocess.run(["hooks", "--help"], cwd=project.home, env=project.env,
                               capture_output=True, timeout=5, check=True)
    assert b"save the input from the next matching hook run" in elsewhere.stdout
    with project.running_capture() as foreground:
        project.start(foreground)
        command = project.wrapper()
        assert os.fsencode(python) in os.fsencode(command)
        raw = event()
        result = subprocess.run(["/usr/bin/env", "-i", "/bin/sh", "-c", command],
                                cwd=project.path, input=raw, capture_output=True, timeout=5)
        assert not result.stderr and result.returncode == 0 and result.stdout == raw
        foreground.communicate(timeout=5)
        assert foreground.returncode == 0
    assert (project.case() / "event.json").read_bytes() == raw
    project.restored()
