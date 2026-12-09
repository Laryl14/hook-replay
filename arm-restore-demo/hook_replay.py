"""Feasibility probe for one PostToolUse / Read command in project hooks.json."""

import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import signal
import stat
import subprocess
import sys
import tempfile


SELECTOR = "PostToolUse/Read"


def atomic_write(path, data, mode=0o600):
    fd, name = tempfile.mkstemp(prefix=".replay-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            os.fchmod(stream.fileno(), mode)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def write_json(path, value):
    atomic_write(path, (json.dumps(value, indent=2) + "\n").encode())


def read_json(path):
    return json.loads(path.read_bytes())


@contextmanager
def lock(root):
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW
    with os.fdopen(os.open(root / ".lock", flags, 0o600), "r+b") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def config_snapshot(path):
    mode = path.lstat().st_mode
    if not stat.S_ISREG(mode):
        raise ValueError("Expected a regular .factory/hooks.json file")
    return path.read_bytes(), stat.S_IMODE(mode)


def select(config):
    hooks = [
        hook
        for group in config.get("PostToolUse", [])
        if group.get("matcher") == "Read"
        for hook in group["hooks"]
        if hook.get("type") == "command" and isinstance(hook.get("command"), str)
    ]
    if len(hooks) != 1:
        raise ValueError(f"This probe needs one {SELECTOR} command in project hooks.json")
    return hooks[0]


def arm(case):
    root = case.parent
    root.mkdir(mode=0o700, exist_ok=True)
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Expected an owner-only capture directory")
    config_path = root.parent / "hooks.json"
    with lock(root):
        for previous in root.glob("*/state.json"):
            state = read_json(previous)
            if state["state"] == "armed" or state["restored"] is False:
                raise ValueError("Resolve the previous capture before arming another")
        before, mode = config_snapshot(config_path)
        config = json.loads(before)
        hook = select(config)
        hook["command"] = shlex.join([
            sys.executable, str(Path(__file__).resolve()), "_dispatch", str(case), hook["command"]
        ])
        armed = (json.dumps(config, indent=2) + "\n").encode()
        version = subprocess.check_output(["droid", "--version"], text=True).strip()
        case.mkdir(mode=0o700)
        atomic_write(case / "original.json", before)
        atomic_write(case / "armed.json", armed)
        write_json(case / "state.json", {
            "state": "armed", "restored": None, "mode": mode, "droid_version": version,
        })
        if config_snapshot(config_path) != (before, mode):
            raise ValueError("Hook changed while arming; did not replace it")
        atomic_write(config_path, armed, mode)
    print(f"Armed {SELECTOR} (case {case.name})")


def finish(case, state, phase):
    config = case.parent.parent / "hooks.json"
    state["state"] = phase
    state["restored"] = False
    try:
        current = config_snapshot(config)
        original = ((case / "original.json").read_bytes(), state["mode"])
        armed = ((case / "armed.json").read_bytes(), state["mode"])
        if current == armed:
            atomic_write(config, *original)
            state["restored"] = True
        elif current == original:
            state["restored"] = True
    except (OSError, ValueError):
        pass
    write_json(case / "state.json", state)


def dispatch(case, original):
    child = ["/bin/sh", "-c", original]
    raw = None
    captured = False
    try:
        with lock(case.parent):
            state = read_json(case / "state.json")
            event_file = case / "event.json"
            if state["state"] == "armed" and not event_file.exists():
                raw = sys.stdin.buffer.read()
                try:
                    atomic_write(event_file, raw)
                    captured = True
                finally:
                    finish(case, state, "captured" if captured else "capture_error")
    except (OSError, ValueError):
        # Do not send probe errors to the hook stream or skip the original command.
        pass
    if raw is None:
        # Handles a second event already dispatched with the old config, or a cancel race.
        os.execv(child[0], child)
    status = subprocess.run(child, input=raw).returncode
    if captured:
        try:
            event = json.loads(raw)
            write_json(case / "result.json", {
                "event": "PostToolUse",
                "tool": "Read",
                "droid_version": state["droid_version"],
                "invocations": 1,
                "exit_status": status,
                "read_response_type": type(event["tool_response"]).__name__,
            })
        except (OSError, ValueError, KeyError):
            pass
    if status < 0:
        try:
            signal.signal(-status, signal.SIG_DFL)
        except (OSError, ValueError):
            pass
        os.kill(os.getpid(), -status)
    return status


def main():
    if sys.argv[1:2] == ["_dispatch"]:
        return dispatch(Path(sys.argv[2]), sys.argv[3])
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list")
    for name in ("arm", "cancel", "status", "report", "replay"):
        sub = commands.add_parser(name)
        if name == "arm":
            sub.add_argument("hook", choices=[SELECTOR])
        sub.add_argument("case", help="New case name when arming")
        if name == "replay":
            sub.add_argument("command", nargs="+")
    args = parser.parse_args()
    factory = Path.cwd() / ".factory"
    if args.action == "list":
        original, _ = config_snapshot(factory / "hooks.json")
        print(f"{SELECTOR}  {select(json.loads(original))['command']}")
        return 0
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.case):
        parser.error("case must contain only letters, digits, hyphens or underscores")
    case = factory / ".hook-replay" / args.case
    if args.action == "arm":
        arm(case)
        return 0
    if args.action == "replay":
        with (case / "event.json").open("rb") as raw:
            return subprocess.run(args.command, stdin=raw).returncode
    if args.action == "report":
        if not (case / "state.json").is_file():
            parser.error("unknown case")
        if not (case / "event.json").exists():
            print("no event captured")
        elif not (case / "result.json").exists():
            print("event captured; no command result recorded")
            return 1
        else:
            print(json.dumps(read_json(case / "result.json")))
        return 0
    with lock(case.parent):
        state = read_json(case / "state.json")
        if args.action == "cancel" and state["state"] == "armed":
            finish(case, state, "cancelled")
        print(f"{state['state']}; configuration " + (
            "restored" if state["restored"] else "not restored" if state["restored"] is False else "armed"
        ))
        return int(state["restored"] is False)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
