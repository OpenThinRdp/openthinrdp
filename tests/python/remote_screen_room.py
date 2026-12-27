"""What the tests of test_remote_screen*.py share."""

import contextlib
import io
import shutil
import socket
import struct
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any

import fakes
from fakes import Device
from otr import remote_screen
from otr.remote_screen import __main__ as command
from otr.remote_screen import bridge, serve
from recorder import noted

TOKEN = "Tok_en-0123456789abcdefAB"


MASK = b"\1\2\3\4"


class X11vnc:
    """Says its banner, keeps what it is sent."""

    def __init__(self) -> None:
        self.listening = socket.create_server(("127.0.0.1", 0))
        self.port = self.listening.getsockname()[1]

    def viewer(self) -> socket.socket:
        connection, _ = self.listening.accept()
        connection.settimeout(3)
        connection.sendall(b"RFB 003.008\n")
        return connection


def frame(kind: int, data: bytes, first: int = 0x80) -> bytes:
    """As a browser sends it: masked. FIRST: its flags."""
    size = len(data)
    if size < 126:
        head = struct.pack(">BB", first | kind, 0x80 | size)
    elif size < 1 << 16:
        head = struct.pack(">BBH", first | kind, 0x80 | 126, size)
    else:
        head = struct.pack(">BBQ", first | kind, 0x80 | 127, size)
    return head + MASK + bytes(byte ^ MASK[at % 4] for at, byte in enumerate(data))


def received(browser: io.BufferedReader) -> tuple[int, bytes]:
    first, size = browser.read(2)
    if size == 126:
        size = struct.unpack(">H", browser.read(2))[0]
    elif size == 127:
        size = struct.unpack(">Q", browser.read(8))[0]
    return first & 0x0F, browser.read(size)


class Bridged(unittest.TestCase):
    def setUp(self) -> None:
        self.said: list[str] = []
        fakes.patch_all(self, [(bridge, "log", self.said.append)])
        web = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, web)
        (web / "index.html").write_text("<html>viewer</html>")
        (web / "empty").mkdir()
        self.vnc = X11vnc()
        self.addCleanup(self.vnc.listening.close)
        self.bridge = bridge.Bridge(0, self.vnc.port, str(web), TOKEN)
        self.port = self.bridge.server_address[1]
        self.serving = threading.Thread(target=self.bridge.serve_forever, args=(0.05,))
        self.serving.start()
        self.addCleanup(self.serving.join)
        self.addCleanup(self.bridge.server_close)
        self.addCleanup(self.bridge.shutdown)

    def ask(self, path: str, verb: str = "GET", **headers: str) -> tuple[str, dict[str, str], io.BufferedReader]:
        """The status and the headers of the answer, then what follows."""
        connection = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        self.addCleanup(connection.close)
        sent = {"Host": f"127.0.0.1:{self.port}", **{name.replace("_", "-"): value for name, value in headers.items()}}
        lines = [f"{verb} {path} HTTP/1.1", *(f"{name}: {value}" for name, value in sent.items()), "", ""]
        connection.sendall("\r\n".join(lines).encode())
        answer = connection.makefile("rb")
        self.addCleanup(answer.close)
        status = answer.readline().decode().split(" ")[1]
        fields = iter(lambda: answer.readline().decode().strip(), "")
        self.browser = connection
        return status, dict(line.split(": ", 1) for line in fields), answer

    def websocket(self, path: str = f"/websockify?token={TOKEN}", **headers: str) -> Any:
        key = {"Sec_WebSocket_Key": "dGhlIHNhbXBsZSBub25jZQ==", "Sec_WebSocket_Version": "13"}
        return self.ask(path, Upgrade="websocket", Connection="Upgrade", **key, **headers)

    def status(self, path: str, **headers: str) -> Any:
        return self.websocket(path, **headers)[0]


class Room(Device):
    def setUp(self) -> None:
        super().setUp()
        self.said: list[str] = []
        self.ran: list[tuple[str, ...]] = []
        self.answer, self.running, self.active = 0, True, True
        self.holders = {remote_screen.VIEWER: 101, remote_screen.VNC: 102}
        self.secret = self.folder / "rs"
        for module in (command, serve, bridge):
            for name, where in (("FOLDER", ""), ("PASSWORD", "vnc.pass"), ("TOKEN", "token")):
                if hasattr(module, name):
                    self.patch(module, name, self.secret / where)
        self.patch(serve, "ON", self.folder / "on")
        self.patch(command, "PROCESSES", self.folder / "proc")
        for process, unit in ((101, "otr-remote-screen.service"), (102, "otr-remote-screen.service"), (666, "x.scope")):
            (self.folder / f"proc/{process}").mkdir(parents=True)
            (self.folder / f"proc/{process}/cgroup").write_text(f"0::/system.slice/{unit}\n")
        self.patch(command.events, "event", self.said.append)
        self.patch(command.shutil, "which", lambda _: "/usr/bin/x11vnc")
        self.patch(command.asking, "screen_on", lambda: self.running)
        self.patch(command.shell, "output", lambda *_: self.listening())
        self.patch(command.shell, "succeeds", lambda *c: noted(self.ran, tuple(map(str, c)), True))
        self.patch(command.shell, "active", lambda _: self.active)
        self.patch(command.shell, "code", self.question)
        self.patch(command.time, "sleep", lambda _: None)

    def listening(self) -> str:
        return "".join(
            f'LISTEN 0 5 127.0.0.1:{port} 0.0.0.0:* users:(("x",pid={process},fd=3))\n'
            for port, process in self.holders.items()
        )

    def question(self, *command: str, **_: object) -> int:
        self.shown = list(command)
        return self.answer

    def start(self, **settings: str) -> tuple[int, dict[str, str]]:
        self.settings(**settings)
        self.ran.clear()
        with contextlib.redirect_stdout(io.StringIO()) as said:
            code = command.main(["start"])
        return code, dict(line.split("=", 1) for line in said.getvalue().splitlines())


# In place of runuser: x11vnc ends first, the notice again and again, the bridge never
RUNUSER = """#!/bin/bash
echo "$*" >>"${0%/*}/../ran"
case $* in *x11vnc*) sleep 0.5 ;; *bridge*) sleep 60 ;; esac
"""
