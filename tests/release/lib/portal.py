"""portal.py PORT: a proxy on 127.0.0.1 that answers every request with a sign-in page, as a company's proxy does to a
device that is not signed in to it (scenarios/update-offline-proxy.sh)."""

import http.server
import sys

PAGE = b"<!DOCTYPE html><title>Sign in</title><form>User <input> Password <input></form>\n"


class Portal(http.server.BaseHTTPRequestHandler):
    def answer(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(PAGE)

    do_GET = do_HEAD = do_CONNECT = answer


if __name__ == "__main__":
    http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Portal).serve_forever()
