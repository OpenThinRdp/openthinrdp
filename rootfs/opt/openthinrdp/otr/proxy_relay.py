"""run proxy_relay: the sign-in to the proxy of the site, done once, as root (openthinrdp-proxy.service, only when PROXY
names a user). The programs of the device take 127.0.0.1 as their proxy with no password; this one answers the proxy
with the user of PROXY and the password of the secret, by NTLM (or Negotiate with NTLM inside) or "Basic". It listens on
this device alone. One request to each connection; CONNECT becomes a tunnel."""

import base64
import http.client
import io
import os
import select
import socket
import socketserver
import sys
import time
from dataclasses import dataclass

from . import conf, files, ntlm, proxy, secret

HEAD_MOST = 65536  # bytes of the head of a request
BODY_MOST = 64 * 1024 * 1024  # of its body: none of the device sends near that
SECONDS = 60  # a proxy or a program that says nothing that long, before the tunnel
CHUNK = 65536
# of one hop: never passed on
OF_THE_HOP = ("connection", "proxy-connection", "proxy-authorization", "proxy-authenticate", "keep-alive")


@dataclass(frozen=True)
class Request:
    method: str
    target: str
    headers: tuple[str, ...]
    body: bytes

    def to_proxy(self, login: str, *, with_body: bool = True) -> bytes:
        body = self.body if with_body else b""
        lines = [f"{self.method} {self.target} HTTP/1.1", *self.headers]
        if self.body:
            lines.append(f"Content-Length: {len(body)}")
        if login:
            lines.append(f"Proxy-Authorization: {login}")
        lines.append("Proxy-Connection: keep-alive")
        return files.to_bytes("\r\n".join(lines) + "\r\n\r\n") + body


def _head(stream: io.BufferedIOBase) -> list[str] | None:
    """The lines up to the empty one; None = none such."""
    lines: list[str] = []
    size = 0
    while True:
        line = stream.readline(HEAD_MOST)
        size += len(line)
        if not line or size > HEAD_MOST:
            return None
        if line in (b"\r\n", b"\n"):
            return lines
        lines.append(line.rstrip(b"\r\n").decode(files.ENCODING, files.ERRORS))


def _name(line: str) -> str:
    return line.partition(":")[0].strip().lower()


def read_request(stream: io.BufferedIOBase) -> Request | None:
    """None = no request we pass on."""
    lines = _head(stream)
    first = lines[0].split(" ") if lines else []
    # a request for a proxy alone: not the "GET /path" a web page could send to 127.0.0.1
    if not lines or len(first) != 3 or not (first[0] == "CONNECT" or first[1].lower().startswith("http://")):
        return None
    fields = {_name(line): line.partition(":")[2].strip() for line in lines[1:]}
    length = fields.get("content-length", "0")
    if "transfer-encoding" in fields or not files.digits(length) or int(length) > BODY_MOST:
        return None
    kept = tuple(line for line in lines[1:] if _name(line) not in (*OF_THE_HOP, "content-length"))
    return Request(first[0], first[1], kept, stream.read(int(length)))


class Upstream:
    """The connection to the proxy of the site. NTLM signs in a connection, so it stays the same while it can."""

    def __init__(self, site: proxy.Proxy) -> None:
        self.site = site
        self.sock: socket.socket | None = None

    def connect(self) -> socket.socket:
        self.close()
        self.sock = socket.create_connection((self.site.host.strip("[]"), self.site.port), SECONDS)
        return self.sock

    def close(self) -> None:
        if self.sock:
            self.sock.close()
            self.sock = None

    def send(self, request: Request, login: str, *, with_body: bool = True) -> http.client.HTTPResponse:
        sock = self.sock or self.connect()
        sock.sendall(request.to_proxy(login, with_body=with_body))
        answer = http.client.HTTPResponse(sock, method=request.method)
        answer.begin()
        return answer

    def drop(self, answer: http.client.HTTPResponse) -> None:
        """A 407 read to its end; a proxy that closes after it gets a new connection."""
        closes = answer.will_close
        answer.read()
        if closes:
            self.close()


def _offered(answer: http.client.HTTPResponse) -> dict[str, str]:
    """scheme in lower case -> what follows it, of each Proxy-Authenticate."""
    found = {}
    for value in answer.headers.get_all("Proxy-Authenticate") or []:
        scheme, _, data = value.strip().partition(" ")
        found[scheme.lower()] = data.strip()
    return found


def signed_in(up: Upstream, request: Request, password: str) -> http.client.HTTPResponse:
    """The answer of the proxy to REQUEST, signed in as it asks: still a 407 when it refuses the login."""
    answer = up.send(request, "")
    if answer.status != http.client.PROXY_AUTHENTICATION_REQUIRED:
        return answer
    offered = _offered(answer)
    up.drop(answer)
    for scheme in ("NTLM", "Negotiate"):
        if scheme.lower() in offered:
            return _ntlm(up, request, scheme, password)
    token = base64.b64encode(files.to_bytes(f"{up.site.user}:{password}")).decode("ascii")
    return up.send(request, f"Basic {token}")


def _ntlm(up: Upstream, request: Request, scheme: str, password: str) -> http.client.HTTPResponse:
    first = base64.b64encode(ntlm.negotiate()).decode("ascii")
    answer = up.send(request, f"{scheme} {first}", with_body=False)
    data = _offered(answer).get(scheme.lower(), "")
    if answer.status != http.client.PROXY_AUTHENTICATION_REQUIRED or not data:
        return answer
    answer.read()  # the same connection goes on: the challenge is of it
    message = ntlm.authenticate(up.site.user, password, base64.b64decode(data), os.urandom(8), time.time())
    return up.send(request, f"{scheme} {base64.b64encode(message).decode('ascii')}")


def _said(status: int, reason: str, headers: list[tuple[str, str]]) -> bytes:
    lines = [f"HTTP/1.1 {status} {reason}", *(f"{name}: {value}" for name, value in headers), "Connection: close"]
    return files.to_bytes("\r\n".join(lines) + "\r\n\r\n")


def _tunnel(program: socket.socket, server: socket.socket) -> None:
    """Both ways until one of them ends."""
    ends = {program: server, server: program}
    for end in ends:
        end.settimeout(None)
        end.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    while True:
        for source in select.select(list(ends), [], [])[0]:
            data = source.recv(CHUNK)
            if not data:
                return
            ends[source].sendall(data)


def _back(program: socket.socket, up: Upstream, request: Request, answer: http.client.HTTPResponse) -> None:
    """The answer of the proxy given to the program: a tunnel, or the page."""
    if request.method == "CONNECT" and answer.status == http.client.OK and up.sock:
        up.sock.setblocking(False)
        early = answer.fp.peek()  # what came with the answer, without waiting for more
        up.sock.setblocking(True)
        program.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n" + (early or b""))
        _tunnel(program, up.sock)
        return
    dropped = (*OF_THE_HOP, "transfer-encoding")  # the body goes on as it is read, to the end of the connection
    headers = [(name, value) for name, value in answer.headers.items() if name.lower() not in dropped]
    program.sendall(_said(answer.status, answer.reason, headers))
    while data := answer.read1(CHUNK):
        program.sendall(data)


def serve(program: socket.socket, stream: io.BufferedIOBase) -> None:
    program.settimeout(SECONDS)
    request = read_request(stream)
    if request is None:
        program.sendall(_said(400, "Bad Request", [("Content-Length", "0")]))
        return
    site = proxy.read(conf.Layers().get("PROXY"))
    if not site or not site.user:
        program.sendall(_said(503, "No proxy with a user here", [("Content-Length", "0")]))
        return
    password = (secret.PROXY_PASSWORD.read() or "").split("\n")[0]
    up = Upstream(site)
    try:
        try:
            answer = signed_in(up, request, password)
        except (OSError, http.client.HTTPException, ValueError):
            # 504 is what proxy.failure reads as "the proxy does not answer"
            program.sendall(_said(504, "The proxy does not answer", [("Content-Length", "0")]))
            return
        _back(program, up, request, answer)
    finally:
        up.close()


class Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        try:
            serve(self.connection, self.rfile)
        except (OSError, http.client.HTTPException):
            pass  # one of the two ends went away


class Relay(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, port: int = proxy.RELAY_PORT) -> None:
        super().__init__(("127.0.0.1", port), Handler)


def main() -> int:
    with Relay() as server:
        server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
