import hashlib
import json
import os
import sys


raw = sys.stdin.buffer.read()
if audit := os.environ.get("DEMO_INVOCATIONS"):
    fd = os.open(audit, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "w") as stream:
        stream.write(hashlib.sha256(raw).hexdigest() + "\n")

event = json.loads(raw)
if (event["hook_event_name"], event["tool_name"]) != ("PostToolUse", "Read"):
    sys.exit("expected a PostToolUse Read event")
content = event["tool_response"]["content"]
key, separator, value = content.rstrip("\n").partition("=")
if (key, separator) != ("inventory", "=") or not value or "\n" in value:
    sys.exit("expected one inventory record")
print(json.dumps({"systemMessage": f"DEMO: processed inventory={value}"}))
