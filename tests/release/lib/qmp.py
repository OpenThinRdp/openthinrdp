#!/usr/bin/env python3
"""One QMP command to a QEMU monitor socket: qmp.py <socket> <command> [<arguments as JSON>]"""

import json
import socket
import sys
from typing import Any

s = socket.socket(socket.AF_UNIX)
s.settimeout(30)
s.connect(sys.argv[1])
f = s.makefile("rw")


def send(name: str, args: dict[str, Any] | None = None) -> Any:
    f.write(json.dumps({"execute": name, "arguments": args or {}}) + "\n")
    f.flush()
    while True:
        line = f.readline()
        if not line:
            sys.exit(0 if name == "quit" else "qmp: connection closed")
        answer = json.loads(line)
        if "error" in answer:
            sys.exit("qmp: " + answer["error"]["desc"])
        if "return" in answer:
            return answer["return"]


f.readline()
send("qmp_capabilities")
print(json.dumps(send(sys.argv[2], json.loads(sys.argv[3]) if len(sys.argv) > 3 else None)))
