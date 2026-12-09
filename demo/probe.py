"""One-shot feasibility probe for a single local PostToolUse Read."""

import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys


def save(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as file:
        file.write(data)


def run():
    mode, location, *child = sys.argv[1:]
    case = Path(location)
    event_file = case / "event.json"
    result_file = case / "result.json"
    if mode == "capture":
        version = child.pop(0)
        raw = sys.stdin.buffer.read()
        save(event_file, raw)
        status = subprocess.run(child, input=raw, check=False).returncode
        event = json.loads(raw)
        result = {
            "event": event.get("hook_event_name"),
            "tool": event.get("tool_name"),
            "droid_version": version,
            "invocations": 1,
            "exit_status": status,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "read_response_type": type(event.get("tool_response")).__name__,
        }
        save(result_file, (json.dumps(result) + "\n").encode())
        return status
    if mode == "replay":
        return subprocess.run(child, input=event_file.read_bytes(), check=False).returncode
    if mode == "report":
        if not event_file.exists():
            print("no matching event observed")
            return 0
        if not result_file.exists():
            print("matching event captured; no command result recorded")
            return 1
        result = json.loads(result_file.read_bytes())
        if (result["event"], result["tool"]) != ("PostToolUse", "Read"):
            return 1
        keys = ("event", "tool", "droid_version", "invocations", "exit_status", "read_response_type")
        print(json.dumps({key: result[key] for key in keys}))
        return 0
    return 1


try:
    status = run()
except (OSError, ValueError):
    # Diagnostics belong in local files, not in a hook's stdout or stderr.
    status = 1
if status < 0:
    signal.signal(-status, signal.SIG_DFL)
    os.kill(os.getpid(), -status)
sys.exit(status)
