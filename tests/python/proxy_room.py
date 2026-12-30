"""A proxy of a company for the tests: HTTP, CONNECT for https, a user and a password when asked for. The names it
serves lead nowhere else: what is reached under them went through it. As a program (tests/proxy-tests.sh):
    python3 proxy_room.py PORT LOG NAME=PORT ...   the requests in LOG, NAME answered by 127.0.0.1:PORT
"""

import base64
import http.client
import http.server
import os
import select
import socket
import sys
import threading
from pathlib import Path
from typing import ClassVar
from urllib.parse import urlsplit


class Proxy(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, names: dict[str, int], login: str = "", port: int = 0) -> None:
        """NAMES: the hosts it reaches and the port on this computer of each; LOGIN "user:password" that it asks."""
        super().__init__(("127.0.0.1", port), Handler)
        self.names, self.login = names, login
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

    def allowed(self) -> bool:
        wanted = f"Basic {base64.b64encode(self.server.login.encode()).decode()}"
        if not self.server.login or self.headers.get("Proxy-Authorization") == wanted:
            return True
        self.server.note(f"407 {self.command} {self.path}")
        self.send_response(407)
        self.send_header("Proxy-Authenticate", 'Basic realm="test"')
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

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
            ready = select.select(list(ends), [], [], 10)[0]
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
    proxy = Proxy(served, os.environ.get("PROXY_LOGIN", ""), int(port))
    proxy.log = Path(log)
    proxy.serve_forever()


if __name__ == "__main__":
    main(sys.argv[1:])
