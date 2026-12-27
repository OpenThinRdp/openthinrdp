"""https.py PORT FOLDER CERTIFICATE KEY: FOLDER served with TLS on 127.0.0.1, as github.com is for the VM of a
scenario (qemu forwards the device's 10.0.2.100:443 here)."""

import functools
import http.server
import ssl
import sys


def main(port: str, folder: str, certificate: str, key: str) -> None:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=folder)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", int(port)), handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, key)
    # the handshake in the thread of its connection, not in the one that accepts: a connection that never speaks (a
    # probe of the port, a download killed) would keep every later one waiting
    server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    server.serve_forever()


if __name__ == "__main__":
    main(*sys.argv[1:])
