"""A proxy of a company for the tests: HTTP, CONNECT for https, a user and a password when asked for ("Basic" or NTLM,
which signs in a connection). The names it
serves lead nowhere else: what is reached under them went through it. As a program (tests/proxy-tests.sh):
    python3 proxy_room.py PORT LOG NAME=PORT ...   the requests in LOG, NAME answered by 127.0.0.1:PORT
"""

import base64
import hashlib
import hmac
import http.client
import http.server
import os
import select
import socket
import struct
import sys
import threading
from pathlib import Path
from typing import ClassVar
from urllib.parse import urlsplit

from otr import ntlm

CHALLENGE = bytes.fromhex("0123456789abcdef")
IDLE = 120  # seconds a tunnel may say nothing: a session on an idle desktop


def challenge() -> bytes:
    """The second message: a target information with the name of the domain."""
    name = "TEST".encode("utf-16-le")
    target = struct.pack("<HH", 2, len(name)) + name + bytes(4)
    head = ntlm.SIGNATURE + struct.pack("<IHHII", 2, 0, 0, 48, 0xA0888205)
    return head + CHALLENGE + bytes(8) + struct.pack("<HHI", len(target), len(target), 48) + target


class Proxy(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, names: dict[str, int], login: str = "", port: int = 0, scheme: str = "Basic") -> None:
        """NAMES: the hosts it reaches and the port on this computer of each; LOGIN "user:password" that it asks, by
        SCHEME: "Basic", "NTLM" or "Negotiate" (with NTLM inside)."""
        super().__init__(("127.0.0.1", port), Handler)
        self.names, self.login, self.scheme = names, login, scheme
        self.seen: list[str] = []
        self.log: Path | None = None

    def note(self, said: str) -> None:
        self.seen.append(said)
        if self.log:
            with self.log.open("a") as file:
                file.write(said + "\n")

    def start(self) -> int:
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self.server_port


class Handler(http.server.BaseHTTPRequestHandler):
    server: Proxy
    refused: ClassVar[int] = 407

    protocol_version = "HTTP/1.1"
    signed: bool = False  # this connection, with NTLM

    def allowed(self) -> bool:
        if not self.server.login:
            return True
        offer = self.server.scheme
        given = self.headers.get("Proxy-Authorization", "")
        if offer == "Basic":
            if given == f"Basic {base64.b64encode(self.server.login.encode()).decode()}":
                return True
            offer = 'Basic realm="test"'
        else:
            message = base64.b64decode(given.partition(" ")[2]) if given.startswith(f"{offer} ") else b""
            if message[8:12] == struct.pack("<I", 3) and self.known(message):
                self.signed = True
            if self.signed:
                return True
            if message[8:12] == struct.pack("<I", 1):
                offer = f"{offer} {base64.b64encode(challenge()).decode()}"
        self.server.note(f"407 {self.command} {self.path}")
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.send_response(407)
        self.send_header("Proxy-Authenticate", offer)
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    def known(self, message: bytes) -> bool:
        """The third message against our challenge, worked out as a server does (MS-NLMP 3.3.2)."""

        def field(at: int) -> bytes:
            length, _, offset = struct.unpack_from("<HHI", message, at)
            return message[offset : offset + length]

        login, _, password = self.server.login.partition(":")
        domain, user = ntlm.account(login)
        response, named = field(20), (field(28).decode("utf-16-le"), field(36).decode("utf-16-le"))
        secret = ntlm.md4(password.encode("utf-16-le"))
        key = hmac.new(secret, (user.upper() + domain).encode("utf-16-le"), hashlib.md5).digest()
        proof = hmac.new(key, CHALLENGE + response[16:], hashlib.md5).digest()
        return named == (domain, user) and hmac.compare_digest(proof, response[:16])

    def do_CONNECT(self) -> None:
        if not self.allowed():
            return
        self.server.note(f"CONNECT {self.path}")
        host = self.path.rpartition(":")[0]
        if host not in self.server.names:
            self.send_error(502)
            return
        with socket.create_connection(("127.0.0.1", self.server.names[host]), 10) as origin:
            self.send_response(200)
            self.end_headers()
            self.pipe(self.connection, origin)
        self.close_connection = True

    def pipe(self, one: socket.socket, other: socket.socket) -> None:
        ends = {one: other, other: one}
        while True:
            ready = select.select(list(ends), [], [], IDLE)[0]
            if not ready:
                return
            for source in ready:
                try:
                    data = source.recv(65536)
                    if not data:
                        return
                    ends[source].sendall(data)
                except OSError:
                    return

    def forward(self) -> None:
        if not self.allowed():
            return
        url = urlsplit(self.path)
        self.server.note(f"{self.command} {url.hostname}{url.path}")
        if url.hostname not in self.server.names:
            self.send_error(502)
            return
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        origin = http.client.HTTPConnection("127.0.0.1", self.server.names[url.hostname], timeout=10)
        headers = {k: v for k, v in self.headers.items() if not k.lower().startswith("proxy-")}
        origin.request(self.command, url.path, body or None, headers)
        answer = origin.getresponse()
        data = answer.read()
        self.send_response(answer.status)
        for name, value in answer.getheaders():
            if name.lower() not in ("content-length", "connection", "transfer-encoding", "server", "date"):
                self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)
        origin.close()

    do_GET = do_HEAD = do_POST = forward

    def log_message(self, *_: object) -> None:
        pass


def main(arguments: list[str]) -> None:
    port, log, *names = arguments
    served = {name: int(at) for name, _, at in (each.partition("=") for each in names)}
    login, scheme = os.environ.get("PROXY_LOGIN", ""), os.environ.get("PROXY_SCHEME", "Basic")
    proxy = Proxy(served, login, int(port), scheme)
    proxy.log = Path(log)
    proxy.serve_forever()


if __name__ == "__main__":
    main(sys.argv[1:])
