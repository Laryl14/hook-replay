from contextlib import contextmanager
import json
import os
from pathlib import Path
import selectors
import shlex
import stat
import subprocess
import sys
import time

import pytest

import hooks_replay as hr


MODULE = Path(hr.__file__).resolve()


def event(value="fixture", *, tool="Read", event_name="PostToolUse"):
    return b" \n" + json.dumps({
        "hook_event_name": event_name, "tool_name": tool, "tool_response": value,
    }, ensure_ascii=False).encode() + b"\r\n"


def group(*commands, matcher="Read"):
    result = {"hooks": [{"type": "command", "command": cmd} for cmd in commands]}
    if matcher is not None:
        result["matcher"] = matcher
    return result


def until(predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if value := predicate():
            return value
        time.sleep(0.01)
    raise AssertionError("condition not reached before timeout")


def read_until(process, needle, timeout=7):
    buf = bytearray()
    deadline = time.monotonic() + timeout
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        while needle not in buf:
            if not selector.select(max(0, deadline - time.monotonic())):
                raise AssertionError(f"did not see {needle!r} in {bytes(buf)!r}")
            block = os.read(process.stdout.fileno(), 4096)
            if not block:
                raise AssertionError(f"early exit: {bytes(buf)!r} {process.stderr.read()!r}")
            buf.extend(block)
    return bytes(buf)


class Project:
    def __init__(self, base):
        self.base = base
        self.path = base / "project ' PATH_CANARY"
        self.home = base / "home"
        self.bin = base / "bin"
        self.store = base / "store"
        self.config = self.path / ".factory" / "hooks.json"
        self.config.parent.mkdir(parents=True)
        self.home.mkdir()
        self.bin.mkdir()
        self.env = {
            "PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.home),
            "HOOK_REPLAY_HOME": str(self.store),
        }
        self.version_path = self.bin / "droid"
        self.version_path.write_text("#!/bin/sh\n[ \"$1\" = --version ] && printf '1.27.0\\n'\n")
        self.version_path.chmod(0o700)
        self.cli = [sys.executable, "-I", str(MODULE)]
        self.write({"PostToolUse": [group("/bin/cat")]})

    def write(self, config):
        self.original = config if isinstance(config, bytes) else json.dumps(config, indent=3).encode() + b"\n"
        self.config.write_bytes(self.original)
        self.config.chmod(0o640)

    def restored(self):
        assert self.config.read_bytes() == self.original
        assert stat.S_IMODE(self.config.stat().st_mode) == 0o640

    def run(self, *args, data=None):
        return subprocess.run(self.cli + list(args), input=data, cwd=self.path, env=self.env,
                              capture_output=True, timeout=10)

    @contextmanager
    def running_capture(self):
        process = subprocess.Popen(self.cli + ["capture"], cwd=self.path, env=self.env,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            yield process
        finally:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=5)

    @staticmethod
    def start(process, consent=b"\n"):
        process.stdin.write(consent)
        process.stdin.flush()
        return read_until(process, b"Waiting for the next file read. Continue working in Droid.")

    def wrapper(self):
        groups = json.loads(self.config.read_bytes())["PostToolUse"]
        return next(hook["command"] for entry in groups for hook in entry["hooks"]
                    if hook.get("command", "").startswith(": hr-"))

    def dispatch(self, command, payload, *, env=None, cwd=None):
        return subprocess.run(["/bin/sh", "-c", command], input=payload, cwd=cwd or self.path,
                              env=self.env if env is None else env, capture_output=True, timeout=10)

    def case_paths(self):
        return list(self.store.glob("*/case-*/case.json"))

    def case(self):
        only, = self.case_paths()
        return only.parent

    def manifest(self):
        return json.loads((self.case() / "case.json").read_bytes())

    def program(self, content, name="handler.py"):
        script = self.path / name
        script.write_text(content)
        return f"exec {shlex.quote(sys.executable)} -I {shlex.quote(name)}"


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path.resolve())
