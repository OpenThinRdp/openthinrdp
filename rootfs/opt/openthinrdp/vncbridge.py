#!/usr/bin/python3
"""Remote screen (remote-screen.sh): serves the noVNC viewer and bridges its WebSocket to x11vnc, on 127.0.0.1 only; the
administrator reaches it through the SSH tunnel the manager opens. Standard library only: websockify would bring about
50 MB of Python dependencies to the device.

  vncbridge.py LISTEN_PORT VNC_PORT WEB_DIR [TOKEN_FILE]

TOKEN_FILE holds the per-session token: the WebSocket path must carry ?token=<it> (an older manager does not send one:
such a connection is accepted only from the viewer page this bridge served, its Origin). A request with a Host or an
Origin that is not the bridge's own is refused; after MOST_REFUSED wrong tokens the bridge ends, and with it the remote
screen."""

import base64
import contextlib
import hashlib
import hmac
import http.server
import os
import socket
import struct
import sys
import threading
from pathlib import Path
from typing import BinaryIO, NamedTuple
from urllib.parse import parse_qs, urlsplit

GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
LARGEST_FRAME = 1 << 20  # noVNC sends small messages (keys, pointer, clipboard); anything larger is refused
MOST_REFUSED = 5  # wrong or missing tokens before the bridge ends
MOST_VIEWERS = 4  # open WebSockets at once: more are refused with 503
CONTINUED, TEXT, BINARY, CLOSE, PING, PONG = 0, 1, 2, 8, 9, 10


def log(message: str) -> None:
    print(f"vncbridge: {message}", file=sys.stderr, flush=True)


class Refused(Exception):
    """A frame the bridge does not take."""


class Frame(NamedTuple):
    kind: int
    data: bytes

    @classmethod
    def read(cls, browser: BinaryIO) -> "Frame":
        first, second = exactly(browser, 2)
        size = second & 0x7F
        if size == 126:
            size = struct.unpack(">H", exactly(browser, 2))[0]
        elif size == 127:
            size = struct.unpack(">Q", exactly(browser, 8))[0]
        if first & 0x70 or not first & 0x80:
            raise Refused("a frame with reserved bits or fragmented")
        if size > LARGEST_FRAME:
            raise Refused(f"a frame of {size} bytes")
        mask = exactly(browser, 4) if second & 0x80 else bytes(4)
        return cls(first & 0x0F, unmask(exactly(browser, size), mask))

    def packed(self) -> bytes:
        first, size = 0x80 | self.kind, len(self.data)
        if size < 126:
            return struct.pack(">BB", first, size) + self.data
        if size < 1 << 16:
            return struct.pack(">BBH", first, 126, size) + self.data
        return struct.pack(">BBQ", first, 127, size) + self.data


def exactly(browser: BinaryIO, size: int) -> bytes:
    data = browser.read(size)
    if len(data) < size:
        raise EOFError
    return data


def unmask(data: bytes, mask: bytes) -> bytes:
    """One XOR of two integers over the whole payload: byte by byte Python is slow with large frames."""
    key = (mask * (len(data) // 4 + 1))[: len(data)]
    return (int.from_bytes(data, "big") ^ int.from_bytes(key, "big")).to_bytes(len(data), "big")


class Viewer:
    """A WebSocket open to the browser, and its connection to x11vnc."""

    def __init__(self, browser: socket.socket, sent: BinaryIO, vnc: socket.socket) -> None:
        self.browser, self.sent, self.vnc = browser, sent, vnc
        self.sending = threading.Lock()  # both directions write to the browser

    def run(self) -> None:
        screen = threading.Thread(target=self._screen, daemon=True)
        screen.start()
        try:
            self._input()
        except Refused as e:
            log(f"refused {e}")
        except (EOFError, OSError):
            pass  # the browser left, or x11vnc did
        finally:
            # shutdown first: close() alone does not wake the thread that waits in recv(), and x11vnc would keep
            # counting this viewer
            with contextlib.suppress(OSError):
                self.vnc.shutdown(socket.SHUT_RDWR)
            screen.join(2)
            self.vnc.close()

    def _send(self, frame: Frame) -> None:
        with self.sending:
            self.browser.sendall(frame.packed())

    def _input(self) -> None:
        while (frame := Frame.read(self.sent)).kind != CLOSE:
            if frame.kind == PING:
                self._send(Frame(PONG, frame.data))
            elif frame.kind in (CONTINUED, TEXT, BINARY):
                self.vnc.sendall(frame.data)

    def _screen(self) -> None:
        with contextlib.suppress(OSError):
            while data := self.vnc.recv(65536):
                self._send(Frame(BINARY, data))
        with contextlib.suppress(OSError):
            self.browser.shutdown(socket.SHUT_RDWR)


class Bridge(http.server.ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(self, port: int, vnc_port: int, web: str, token: str) -> None:
        super().__init__(("127.0.0.1", port), Request)
        self.vnc_port, self.web, self.token = vnc_port, web, token
        self.viewers = threading.BoundedSemaphore(MOST_VIEWERS)
        self.wrong, self.counting = 0, threading.Lock()

    def wrong_token(self) -> bool:
        """Counted; True: one too many."""
        with self.counting:
            self.wrong += 1
            return self.wrong >= MOST_REFUSED


class Request(http.server.SimpleHTTPRequestHandler):
    server: Bridge

    def __init__(self, connection: socket.socket, address: tuple[str, int], bridge: Bridge) -> None:
        super().__init__(connection, address, bridge, directory=bridge.web)

    def log_message(self, *_: object) -> None:
        """Only what is refused is said."""

    def list_directory(self, path: object) -> None:
        """No list of a folder: this one holds the viewer only."""
        self.send_error(404)

    def do_HEAD(self) -> None:
        if self._ours():
            super().do_HEAD()
        else:
            self._refuse("host or origin")

    def do_GET(self) -> None:
        if not self._ours():
            self._refuse("host or origin")
        elif self.headers.get("Upgrade", "").lower() != "websocket":
            super().do_GET()
        elif not self._has_token():
            last = self.server.wrong_token()
            self._refuse("token")
            if last:  # a guessing client: remote-screen.sh then ends the screen
                log("too many refused requests: stopping")
                os._exit(3)
        elif not self.server.viewers.acquire(blocking=False):
            log("too many viewers")
            self.send_error(503)
        else:
            try:
                self._websocket()
            finally:
                self.server.viewers.release()

    def _refuse(self, why: str) -> None:
        """Only a wrong token counts: any web page open in the administrator's browser could send a foreign Host or
        Origin, and end the screen."""
        host, origin = self.headers.get("Host"), self.headers.get("Origin")
        log(f"refused a request ({why}) with Host {host!r} Origin {origin!r}")
        self.send_error(403)

    def _ours(self) -> bool:
        """The bridge is reached through the SSH tunnel, whose local port the manager picks: the Host must be this
        machine (127.0.0.1 or localhost, any port), so a rebound DNS name is refused; and an Origin, when a browser
        sends one, must be the page this bridge served, the same address and port as the Host (another page on the
        administrator's machine is refused too)."""
        host = self.headers.get("Host", "").lower()
        name, _, port = host.rpartition(":")
        if (name if port.isdigit() else host) not in ("127.0.0.1", "localhost"):
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin.lower() == f"http://{host}"

    def _has_token(self) -> bool:
        """Without one (an older manager) only the viewer page of this bridge passes: its Origin must be there, and
        _ours has checked whose it is."""
        if not self.server.token:
            return True
        given = parse_qs(urlsplit(self.path).query).get("token")
        if given is None:
            return self.headers.get("Origin") is not None
        return hmac.compare_digest(given[0].encode(), self.server.token.encode())

    def _websocket(self) -> None:
        self._upgrade()
        try:
            vnc = socket.create_connection(("127.0.0.1", self.server.vnc_port))
        except OSError as e:
            log(f"cannot reach x11vnc on port {self.server.vnc_port}: {e}")
            return
        Viewer(self.connection, self.rfile, vnc).run()

    def _upgrade(self) -> None:
        key = self.headers.get("Sec-WebSocket-Key", "")
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", base64.b64encode(hashlib.sha1(key.encode() + GUID).digest()).decode())
        if "binary" in self.headers.get("Sec-WebSocket-Protocol", ""):
            self.send_header("Sec-WebSocket-Protocol", "binary")
        self.end_headers()
        self.close_connection = True


def main(given: list[str]) -> int:
    try:
        port, vnc_port, web, *token_file = given
        token = Path(*token_file).read_text(encoding="ascii").strip() if token_file else ""
        bridge = Bridge(int(port), int(vnc_port), web, token)
    except (ValueError, OSError, TypeError) as e:
        print(f"usage: vncbridge.py LISTEN_PORT VNC_PORT WEB_DIR [TOKEN_FILE] ({e})", file=sys.stderr)
        return 2
    bridge.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
