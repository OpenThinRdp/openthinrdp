#!/usr/bin/python3
# Remote screen (remote-screen.sh): serves the noVNC viewer and bridges its WebSocket to x11vnc, on 127.0.0.1 only;
# the administrator reaches it through the SSH tunnel the manager opens. Standard library only: websockify would
# bring about 50 MB of Python dependencies to the device.
#   vncbridge.py LISTEN_PORT VNC_PORT WEB_DIR [TOKEN_FILE]
# TOKEN_FILE holds the per-session token: the WebSocket path must carry ?token=<it> (an older manager does not send one:
# such a connection is accepted only from the viewer page this bridge served, its Origin). A request with a Host or an
# Origin that is not the bridge's own is refused; after MAXREFUSED wrong tokens the bridge ends, and with it the remote
# screen.
import base64, hashlib, hmac, http.server, os, urllib.parse, socket, socketserver, struct, sys, threading

GUID = b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
MAXFRAME = 1 << 20      # noVNC sends small messages (keys, pointer, clipboard); anything larger is refused
MAXREFUSED = 5          # wrong or missing tokens before the bridge ends
MAXVIEWERS = 4          # open WebSockets at once: more are refused with 503
LPORT = VPORT = WEB = TOKEN = None
refused = [0]
refused_lock = threading.Lock()
viewers = threading.BoundedSemaphore(MAXVIEWERS)


def log(msg):
    print('vncbridge: ' + msg, file=sys.stderr, flush=True)


def refuse(handler, why, count=False):
    # a refused request is logged; a wrong token is also counted: a guessing client ends the bridge (remote-screen.sh
    # then ends the screen). A foreign Host or Origin is not counted: any web page open in the administrator's browser
    # could send those and end the screen
    host, origin = handler.headers.get('Host'), handler.headers.get('Origin')
    log('refused a request (%s) with Host %r Origin %r' % (why, host, origin))
    if not count:
        return handler.send_error(403)
    with refused_lock:
        refused[0] += 1
        last = refused[0] >= MAXREFUSED
    handler.send_error(403)
    if last:
        log('too many refused requests: stopping')
        os._exit(3)


def unmask(data, mask):
    # one integer XOR over the whole payload: a per-byte Python loop is slow for large frames
    if not data:
        return b''
    key = (mask * (len(data) // 4 + 1))[:len(data)]
    return (int.from_bytes(data, 'big') ^ int.from_bytes(key, 'big')).to_bytes(len(data), 'big')


def frame(op, data):
    n = len(data)
    if n < 126:
        head = struct.pack('>BB', 0x80 | op, n)
    elif n < 65536:
        head = struct.pack('>BBH', 0x80 | op, 126, n)
    else:
        head = struct.pack('>BBQ', 0x80 | op, 127, n)
    return head + data


def hang_up(vnc, reader):
    # shutdown first: close() alone does not wake the reader thread blocked in recv(), and x11vnc would keep
    # counting this viewer
    try:
        vnc.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    reader.join(2)
    try:
        vnc.close()
    except OSError:
        pass


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=WEB, **k)

    def log_message(self, *a):
        pass

    def list_directory(self, path):
        # no folder listings: the web folder holds the viewer only
        self.send_error(404)
        return None

    def host_ok(self):
        # the bridge is reached through the SSH tunnel, whose local port the manager picks: the Host must be this
        # machine (127.0.0.1 or localhost, any port), so a rebound DNS name is refused; and an Origin, when a browser
        # sends one, must be the page this bridge served, the same address and port as the Host (another page on the
        # administrator's machine is refused too)
        host = self.headers.get('Host', '').lower()
        name, _, port = host.rpartition(':')
        if (name if port.isdigit() else host) not in ('127.0.0.1', 'localhost'):
            return False
        origin = self.headers.get('Origin')
        return origin is None or origin.lower() == 'http://' + host

    def token_ok(self):
        # the token of the session, compared in constant time; without one (an older manager) only the viewer page of
        # this bridge passes: the Origin must be there (host_ok has checked it is the bridge's own)
        if not TOKEN:
            return True
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('token')
        if q is None:
            return self.headers.get('Origin') is not None
        return hmac.compare_digest(q[0].encode(), TOKEN.encode())

    def read_exact(self, n):
        b = self.rfile.read(n)
        if b is None or len(b) < n:
            raise EOFError
        return b

    def send(self, op, data):
        with self.lock:
            self.connection.sendall(frame(op, data))

    def vnc_to_browser(self, vnc):
        try:
            while True:
                d = vnc.recv(65536)
                if not d:
                    break
                self.send(2, d)
        except OSError:
            pass
        finally:
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def do_HEAD(self):
        if not self.host_ok():
            return refuse(self, 'host or origin')
        return super().do_HEAD()

    def do_GET(self):
        if not self.host_ok():
            return refuse(self, 'host or origin')
        if self.headers.get('Upgrade', '').lower() != 'websocket':
            return super().do_GET()
        if not self.token_ok():
            return refuse(self, 'token', count=True)
        if not viewers.acquire(blocking=False):
            log('too many viewers')
            return self.send_error(503)
        try:
            self.websocket()
        finally:
            viewers.release()

    def upgrade(self):
        key = self.headers.get('Sec-WebSocket-Key', '')
        accept = base64.b64encode(hashlib.sha1(key.encode() + GUID).digest()).decode()
        self.send_response(101)
        self.send_header('Upgrade', 'websocket')
        self.send_header('Connection', 'Upgrade')
        self.send_header('Sec-WebSocket-Accept', accept)
        if 'binary' in self.headers.get('Sec-WebSocket-Protocol', ''):
            self.send_header('Sec-WebSocket-Protocol', 'binary')
        self.end_headers()
        self.wfile.flush()
        self.close_connection = True
        self.lock = threading.Lock()

    def read_frame(self):
        # (opcode, payload) of one frame from the browser; None: one refused
        b0, b1 = self.read_exact(2)
        op, n = b0 & 0x0F, b1 & 0x7F
        if n == 126:
            n = struct.unpack('>H', self.read_exact(2))[0]
        elif n == 127:
            n = struct.unpack('>Q', self.read_exact(8))[0]
        if b0 & 0x70 or not b0 & 0x80:
            log('refused a frame with reserved bits or fragmented')
            return None
        if n > MAXFRAME:
            log('refused a frame of %d bytes' % n)
            return None
        mask = self.read_exact(4) if b1 & 0x80 else b'\0\0\0\0'
        return op, unmask(self.read_exact(n), mask)

    def browser_to_vnc(self, vnc):
        try:
            while got := self.read_frame():
                op, data = got
                if op == 8:      # close
                    break
                if op == 9:      # ping
                    self.send(10, data)
                elif op in (0, 1, 2):
                    vnc.sendall(data)
        except (EOFError, OSError, ValueError):
            pass

    def websocket(self):
        self.upgrade()
        try:
            vnc = socket.create_connection(('127.0.0.1', VPORT))
        except OSError as e:
            log('cannot reach x11vnc on port %d: %s' % (VPORT, e))
            return
        reader = threading.Thread(target=self.vnc_to_browser, args=(vnc,), daemon=True)
        reader.start()
        try:
            self.browser_to_vnc(vnc)
        finally:
            hang_up(vnc, reader)


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main(argv):
    global LPORT, VPORT, WEB, TOKEN
    try:
        if len(argv) not in (4, 5):
            raise ValueError
        LPORT, VPORT, WEB = int(argv[1]), int(argv[2]), argv[3]
        if len(argv) == 5:
            with open(argv[4]) as f:
                TOKEN = f.read().strip()
    except (ValueError, OSError):
        print('usage: vncbridge.py LISTEN_PORT VNC_PORT WEB_DIR [TOKEN_FILE]', file=sys.stderr)
        return 2
    Server(('127.0.0.1', LPORT), Handler).serve_forever()


if __name__ == '__main__':
    sys.exit(main(sys.argv))
