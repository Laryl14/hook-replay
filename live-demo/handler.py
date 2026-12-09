"""Deliberately failing Read hook with an independent, local test audit."""

import hashlib
import json
import os
from pathlib import Path
import sys
import time


raw = sys.stdin.buffer.read()
event = json.loads(raw)
record = {
    "fixture": Path(event["tool_input"]["file_path"]).name,
    "bytes": len(raw),
    "sha256": hashlib.sha256(raw).hexdigest(),
    "monotonic_ns": time.monotonic_ns(),
}
path = Path(__file__).resolve().with_name("audit.jsonl")
line = (json.dumps(record) + "\n").encode()
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
try:
    os.write(fd, line)
finally:
    os.close(fd)

# Read returns the text itself, not an object with a content field.
content = event["tool_response"]["content"]
print(content)
