"""The server of otrd: who asks, what, and the answer."""

import contextlib
import io
import os
import pwd
import socket
import struct
import threading
import time
import traceback
from collections.abc import Mapping
from io import BufferedIOBase

from .. import events, paths
from . import fields, wire
from .operations import OPERATIONS, Function
from .script import Script

ASK = 5  # seconds to send the whole request
TAKE = 10  # seconds to take a line of the answer
AT_ONCE = 16  # operations at the same time
FIRST = 3  # the descriptor systemd gives

Operations = Mapping[str, Script | Function]


def caller_of(connection: socket.socket) -> int:
    """The account of the process at the other end, as the kernel says."""
    _, uid, _ = struct.unpack("3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))
    return int(uid)


def request_of(connection: socket.socket) -> dict[str, object] | None:
    """OSError: not all of it came in time."""
    end, said = time.monotonic() + ASK, b""
    while b"\n" not in said and len(said) <= wire.LIMIT:
        connection.settimeout(max(0, end - time.monotonic()))
        more = connection.recv(wire.LIMIT)
        if not more:
            break
        said += more
    return wire.read(io.BytesIO(said))


class Reply:
    """To a kiosk that may have gone: the work goes on to its end all the same."""

    def __init__(self, stream: BufferedIOBase) -> None:
        self.stream: BufferedIOBase | None = stream

    def say(self, **message: object) -> None:
        if self.stream:
            try:
                wire.write(self.stream, **message)
            except OSError:
                self.stream = None


class Server:
    def __init__(self, listener: socket.socket, kiosk: pwd.struct_passwd, operations: Operations = OPERATIONS) -> None:
        self.listener, self.kiosk, self.operations = listener, kiosk, operations
        self.free = threading.BoundedSemaphore(AT_ONCE)

    def forever(self) -> None:
        while True:
            connection, _ = self.listener.accept()
            self.free.acquire()  # the next one waits in the queue of the socket
            threading.Thread(target=self._thread, args=(connection,), daemon=True).start()

    def _thread(self, connection: socket.socket) -> None:
        try:
            with contextlib.suppress(BrokenPipeError):  # who asked is gone: the work was done all the same
                self.serve(connection)
        finally:
            self.free.release()

    def serve(self, connection: socket.socket) -> None:
        """One request, its answer."""
        with connection, connection.makefile("wb") as stream:
            answer = Reply(stream)
            try:
                request = request_of(connection)
            except (OSError, wire.Bad):
                return answer.say(refused="request")
            finally:
                connection.settimeout(TAKE)
            if request is not None:
                self.do(request, caller_of(connection), answer)

    def _caller(self, uid: int) -> dict[str, str] | None:
        """What the programs find in their environment: for the kiosk as sudo says it (settings/device.py checks it),
        nothing for root."""
        if uid == self.kiosk.pw_uid:
            return {"SUDO_UID": str(uid), "SUDO_GID": str(self.kiosk.pw_gid)}
        return {} if uid == 0 else None

    def do(self, request: dict[str, object], uid: int, answer: Reply) -> None:
        caller, name = self._caller(uid), request.get("do")
        operation = self.operations.get(name) if isinstance(name, str) else None
        if caller is None or operation is None:
            return answer.say(refused="account" if caller is None else "operation")
        given = request.get("with", {})
        if bad := fields.wrong(operation.fields, given):
            return answer.say(refused=f"field {bad}")
        assert isinstance(given, dict)
        work = operation.run(given, caller)
        try:
            while True:
                answer.say(line=next(work))
        except StopIteration as end:
            answer.say(done=end.value)
        except Exception as e:  # noqa: BLE001 - one request never ends the service; the values stay out of the events
            traceback.print_tb(e.__traceback__)
            events.event(f"otrd: {name} failed ({type(e).__name__})")
            answer.say(refused="error")


def given_by_systemd() -> socket.socket:
    if os.environ.get("LISTEN_PID") != str(os.getpid()) or os.environ.get("LISTEN_FDS") != "1":
        raise SystemExit("otrd: started by openthinrdp-otrd.socket only")
    for name in ("LISTEN_PID", "LISTEN_FDS", "LISTEN_FDNAMES"):
        os.environ.pop(name, None)
    os.set_inheritable(FIRST, False)
    return socket.socket(fileno=FIRST)


def main() -> None:
    Server(given_by_systemd(), pwd.getpwnam(paths.KIOSK_USER)).forever()


if __name__ == "__main__":
    main()
