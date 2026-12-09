"""Failing integration fixture. The append-only audit is test instrumentation."""

import hashlib
import json
import os
from pathlib import Path
import sys


raw = sys.stdin.buffer.read()
event = json.loads(raw)
audit_dir = Path(__file__).resolve().parent / "private"
audit_dir.mkdir(mode=0o700, exist_ok=True)
record = {
    "tool": event["tool_name"],
    "fixture": Path(event["tool_input"]["file_path"]).name,
    "sha256": hashlib.sha256(raw).hexdigest(),
}
fd = os.open(audit_dir / "invocations.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
with os.fdopen(fd, "a") as audit:
    audit.write(json.dumps(record) + "\n")

# Staged bug: Read returns the text itself, not a content object.
content = event["tool_response"]["content"]
print(content)
