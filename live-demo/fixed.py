"""Corrected Read hook. It does not write anything to external systems."""

import json
import sys


event = json.load(sys.stdin)
content = event["tool_response"]
key, separator, value = content.strip().partition("=")
if (key, separator) != ("inventory", "=") or not value or "\n" in value:
    sys.exit("expected one inventory record")
print(json.dumps({"systemMessage": f"DEMO: processed inventory={value}"}))
