"""Measure cold processes through the installed CLI without a Droid session."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import tempfile
from threading import Event, Thread
import time


LIMIT = 8 * 1024 * 1024


def summarize(values):
    return {name: round(value / 1_000_000, 2) for name, value in (
        ("median_ms", statistics.median(values)), ("min_ms", min(values)), ("max_ms", max(values)),
    )}


def probe(command, raw, project, environment):
    start = time.monotonic_ns()
    result = subprocess.run(["/bin/sh", "-c", command], cwd=project, env=environment,
                            input=raw, capture_output=True, check=True, timeout=10)
    observed = time.monotonic_ns()
    assert not result.stderr, result.stderr
    started, finished, length, digest = result.stdout.decode().split()
    assert int(length) == len(raw) and digest == hashlib.sha256(raw).hexdigest()
    return int(started) - start, observed - start, int(finished)


def wait_readiness(case, observed, ready):
    while not ready.is_set() and not observed:
        if json.loads((case / "case.json").read_bytes())["capture"] == "complete":
            observed.append(time.monotonic_ns())
            return
        ready.wait(0.001)


def payload(size):
    event = {
        "hook_event_name": "PostToolUse", "tool_name": "Read",
        "tool_input": {"file_path": "fixture.txt", "offset": 0},
        "tool_response": "",
    }
    overhead = len(json.dumps(event).encode())
    fixture = "inventory=TEST_RECORD\nwith a quote \" and slash \\.\n"
    escaped_length = len(json.dumps(fixture).encode()) - 2
    records, remainder = divmod(size - overhead, escaped_length)
    event["tool_response"] = fixture * records + "X" * remainder
    raw = json.dumps(event).encode()
    assert len(raw) == size
    return raw


def measure(hooks, root, size, trials):
    project = root / "project"
    config = project / ".factory" / "hooks.json"
    raw = payload(size)
    original = config.read_bytes()
    command = json.loads(original)["PostToolUse"][0]["hooks"][0]["command"]
    environment = os.environ | {"HOME": str(root / "home"), "HOOK_REPLAY_HOME": str(root / "store")}
    names = (
        "native_child_start", "wrapped_child_start", "added_child_start",
        "native_end_to_end", "wrapped_end_to_end", "added_end_to_end",
        "child_finish_to_manifest_ready", "ready_to_report_command_exit",
    )
    measurements = {name: [] for name in names}
    for trial in range(trials):
        with subprocess.Popen([hooks, "capture"], cwd=project, env=environment,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as armed:
            try:
                armed.stdin.write(b"\n")
                armed.stdin.flush()
                while line := armed.stdout.readline():
                    if b"Waiting for the next file read" in line:
                        break
                else:
                    raise AssertionError(armed.stderr.read().decode())
                active, = (root / "store").glob("*/case-*")
                wrapper = json.loads(config.read_bytes())["PostToolUse"][0]["hooks"][0]["command"]
                assert re.match(r"^: hr-[0-9a-f]{12}; exec ", wrapper)
                # Use fresh processes and alternate the order. Monitor just the
                # actual private manifest transition at 1 ms poll resolution.
                if trial % 2 == 0:
                    native_start, native_end, _ = probe(command, raw, project, {})
                observed, stop = [], Event()
                watcher = Thread(target=wait_readiness, args=(active, observed, stop), daemon=True)
                watcher.start()
                try:
                    wrapped_start, wrapped_end, child_finish = probe(wrapper, raw, project, {})
                    watcher.join(timeout=2)
                finally:
                    stop.set()
                    watcher.join(timeout=1)
                assert len(observed) == 1
                reported = subprocess.run([hooks, "report"], cwd=project, env=environment,
                                          capture_output=True, check=True, timeout=5)
                report_exit = time.monotonic_ns()
                assert json.loads(reported.stdout)["invocations"] == 1
                if trial % 2:
                    native_start, native_end, _ = probe(command, raw, project, {})
                assert (active / "event.json").read_bytes() == raw
                assert config.read_bytes() == original
                armed.communicate(timeout=5)
                assert armed.returncode == 0
            finally:
                if armed.poll() is None:
                    armed.kill()
                    armed.communicate(timeout=5)
        result = (
            native_start, wrapped_start, wrapped_start - native_start,
            native_end, wrapped_end, wrapped_end - native_end,
            observed[0] - child_finish, report_exit - observed[0],
        )
        for name, value in zip(names, result, strict=True):
            measurements[name].append(value)
        subprocess.run([hooks, "delete", active.name], cwd=project, env=environment,
                       capture_output=True, check=True, timeout=5)
    print(json.dumps({"bytes": size, "trials": trials, **{
        name: summarize(values) for name, values in measurements.items()
    }}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=7)
    args = parser.parse_args()
    if args.trials <= 0:
        parser.error("--trials must be positive")
    hooks = shutil.which("hooks")
    if not hooks:
        parser.error("install hooks and put it on PATH first")
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary).resolve()
        project = root / "project"
        factory = project / ".factory"
        factory.mkdir(parents=True)
        (root / "home").mkdir()
        child = project / "measure.py"
        child.write_text("""\
from time import monotonic_ns
start = monotonic_ns()
import hashlib
import sys
raw = sys.stdin.buffer.read()
digest = hashlib.sha256(raw).hexdigest()
print(start, monotonic_ns(), len(raw), digest)
""")
        command = f"exec {shlex.quote(sys.executable)} -I {shlex.quote(str(child))}"
        (factory / "hooks.json").write_text(json.dumps({"PostToolUse": [{
            "matcher": "Read", "hooks": [{"type": "command", "command": command}],
        }]}))
        for size in (256, LIMIT):
            measure(hooks, root, size, args.trials)


if __name__ == "__main__":
    main()
