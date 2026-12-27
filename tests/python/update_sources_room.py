"""What the tests of test_update_sources*.py share."""

import http.server
import unittest
from typing import ClassVar

import places


class Scratch(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = places.folder_of(self)


class Server(http.server.BaseHTTPRequestHandler):
    """Answers by the name asked: "there" is, "no" is not, "broken" fails, "junk" is no HTTP."""

    paths: ClassVar[list[str]] = []

    def do_GET(self) -> None:
        Server.paths.append(self.path)
        name = self.path.rsplit("/", 1)[1]
        if name == "junk":
            self.wfile.write(b"junk\r\n\r\n")
            return
        self.send_response({"there": 200, "no": 404, "broken": 500}[name])
        self.end_headers()
        self.wfile.write(b"x" * 100_000 if name == "there" else b"")

    def log_message(self, *_: object) -> None:
        pass
