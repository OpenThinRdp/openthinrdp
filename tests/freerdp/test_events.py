"""The events on FREERDP_EVENT_FD, /close-key and udp_broke, against sfreerdp-server under Xvfb."""

import re
import socket
import subprocess
import sys
import threading
import time

from h import Client, Server, T, check, done, run, start_display

sys.path.insert(0, "/otr")
from otr.settings import values

PORT, UDP_PORT, PROXY_PORT = 3390, 3391, 8081
SERVER_ADDRESSES = [
    ("127.0.0.1", "127.0.0.1"),
    ("four.test", "127.0.0.2"),
    ("[::1]", "::1"),
    ("six.test", "::1"),
]
# the keys of a keyboard by keycode: the same key in every layout
CODE = {"shift": 50, "ctrl": 37, "alt": 64, "super": 133, "q": 24, "1": 10, "comma": 59, "period": 60, "tab": 23}
CODE |= {"minus": 20, "semicolon": 47, "slash": 61, "end": 115, "f12": 96, "kp_1": 87, "return": 36}
# (the combination asked for, the keys pressed)
CLOSING = [
    ("ctrl+alt+q", "ctrl alt q"),
    ("Ctrl+F12", "ctrl f12"),
    ("shift+ctrl+q", "shift ctrl q"),
    ("shift+ctrl+end", "shift ctrl end"),
    ("super+return", "super return"),
    ("ctrl+alt+1", "ctrl alt 1"),
    ("shift+ctrl+1", "shift ctrl 1"),
    ("shift+alt+tab", "shift alt tab"),
    ("shift+ctrl+comma", "shift ctrl comma"),
    ("shift+alt+period", "shift alt period"),
    ("shift+ctrl+minus", "shift ctrl minus"),
    ("shift+ctrl+slash", "shift ctrl slash"),
    ("ctrl+alt+kp_1", "ctrl alt kp_1"),
]
# the French keyboard: a digit is typed with Shift, the key is "&" without it
FRENCH = [("shift+ctrl+1", "shift ctrl 1"), ("ctrl+alt+1", "ctrl alt 1"), ("ctrl+alt+ampersand", "ctrl alt 1")]
# not the combination asked for: it goes to the server
OTHERS = [("ctrl+alt+q", "ctrl q"), ("ctrl+alt+q", "ctrl shift alt q"), ("shift+ctrl+1", "shift ctrl q")]
ACCEPTED = ["ctrl+alt+q", "ctrl+alt+kp_enter", "alt+prior", "CTRL+Alt+BackSpace", "super+Scroll_Lock"]
REFUSED = ["shift+q", "q", "alt+ctrl+q", "ctrl+shift+q", "ctrl+ctrl+q", "ctrl+alt+", "ctrl+alt+nokey"]
REFUSED += ["ctrl+alt+shift_l", "ctrl+x+q", "ctrl+" + "a" * 100]


def press(keys: str) -> None:
    run("xdotool", "mousemove", "200", "200")
    time.sleep(0.3)
    codes = [str(CODE[key]) for key in keys.split()]
    for code in codes:
        run("xdotool", "keydown", code)
        time.sleep(0.05)
    for code in reversed(codes):
        run("xdotool", "keyup", code)
        time.sleep(0.05)


def session(*more: str, port: int = PORT) -> Client:
    client = Client(f"127.0.0.1:{port}", *more)
    check(f"the session opens {' '.join(more)}", client.wait("window"), client.text()[-600:])
    time.sleep(2)
    return client


def closes(combination: str, keys: str, note: str = "") -> None:
    client = session(f"/close-key:{combination}")
    press(keys)
    ended = client.wait("ended", 8)
    check(f"{combination} closes{note}", ended and ended.get("by") == "key", ended)
    client.stop()


def keyboard_events(server: Server) -> list[tuple[bool, int]]:
    """(released, scancode) of every keyboard PDU the server received."""
    found = re.findall(r"Client sent a keyboard event \(flags:0x(\w+) code:0x(\w+)\)", server.text())
    return [(bool(int(flags, 16) & 0x8000), int(code, 16)) for flags, code in found]


def close_key(server: Server) -> None:
    for combination, keys in CLOSING:
        closes(combination, keys)
    for combination, keys in OTHERS:
        client = session(f"/close-key:{combination}")
        press(keys)
        check(f"{keys} does not close {combination}", not client.wait("ended", 3) and client.alive())
        client.stop()
    before = len(keyboard_events(server))
    client = session("/close-key:ctrl+alt+q")
    press("ctrl alt q")
    client.wait("ended", 10)
    check("the client leaves by itself", client.code() is not None)
    time.sleep(1)
    q = 0x10
    sent = [event for event in keyboard_events(server)[before:] if event[1] == q]
    check("nothing of q goes to the server, no press nor release", not sent, sent)
    client.stop()
    run("setxkbmap", "fr")
    for combination, keys in FRENCH:
        closes(combination, keys, " on a French keyboard")
    run("setxkbmap", "us")


def _keys() -> list[str]:
    words = re.findall(r"(?<=\|)[a-z_]{2,}(?=\|)", "|" + values.KEY.pattern + "|")
    keys = [*"abcdefghijklmnopqrstuvwxyz0123456789", *words, *(f"kp_{n}" for n in range(10))]
    return keys + [f"f{n}" for n in range(1, 36)]


def names() -> None:
    """Every key the settings of the thin client accept is one /close-key accepts."""
    keys = _keys()
    check("the list of the test is the one of the settings", all(values.KEY.fullmatch(key) for key in keys), keys)
    combinations = [(f"ctrl+alt+{key}", True) for key in keys]
    for combination, good in combinations + [(c, True) for c in ACCEPTED] + [(c, False) for c in REFUSED]:
        client = Client("127.0.0.1:1", f"/close-key:{combination}")
        code = client.code()
        refused = "is not a combination" in client.text()
        if refused == good or code is None:
            check(f"{combination[:30]!r} {'accepted' if good else 'refused'}", False, client.text()[-300:])
        client.stop()
    check(f"{len(keys)} keys of the settings and the others were tried", True)


def address() -> None:
    for security in (["/sec:tls"], ["/sec:nla", "/auth-pkg-list:none,ntlm"]):
        for name, expected in SERVER_ADDRESSES:
            client = Client(f"{name}:{PORT}", *security)
            answered = client.wait("answered")
            said = {"event": "answered", "server": name.strip("[]"), "port": PORT, "address": expected}
            check(f"{security[0]} {name} -> {expected}", answered == said, answered or client.text()[-600:])
            check(f"{security[0]} {name}: connecting, then the desktop", client.wait("window"), client.said)
            client.stop()


def copy(source: socket.socket, target: socket.socket) -> None:
    try:
        while data := source.recv(65536):
            target.sendall(data)
    except OSError:
        return


def proxy(listener: socket.socket) -> None:
    """HTTP CONNECT to the sample server."""
    while True:
        client, _ = listener.accept()
        head = b""
        while b"\r\n\r\n" not in head:
            head += client.recv(1)
        server = socket.create_connection(("127.0.0.1", PORT))
        client.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
        threading.Thread(target=copy, args=(client, server), daemon=True).start()
        threading.Thread(target=copy, args=(server, client), daemon=True).start()


def through_a_proxy() -> None:
    listener = socket.create_server(("127.0.0.1", PROXY_PORT))
    threading.Thread(target=proxy, args=(listener,), daemon=True).start()
    client = Client(f"four.test:{PORT}", f"/proxy:http://127.0.0.1:{PROXY_PORT}")
    answered = client.wait("answered")
    check('through a proxy the address is ""', answered and answered.get("address") == "", answered)
    client.stop()


def udp() -> None:
    server = Server(UDP_PORT, "--udp")
    drop = ["INPUT", "-p", "udp", "--sport", str(UDP_PORT), "-j", "DROP"]
    for silent in (True, False):
        client = Client(f"127.0.0.1:{UDP_PORT}", "/network:auto", "/multitransport:udp")
        check("the session runs over UDP", client.wait("alive", 25, udp=True), client.said[-3:])
        if silent:
            run("iptables", "-A", *drop)
            ended = client.wait("ended", 90)
            check("ended says udp_broke", ended and ended.get("udp_broke") is True, ended or client.text()[-600:])
            run("iptables", "-D", *drop)
        else:
            time.sleep(1)
            client.process.terminate()
            ended = client.wait("ended", 20)
            check("an ordinary end has no udp_broke, no by", ended and not {"udp_broke", "by"} & set(ended), ended)
        client.stop()
    server.stop()


def main() -> None:
    display = start_display()
    with open("/etc/hosts", "a") as hosts:
        hosts.write("127.0.0.2 four.test\n::1 six.test\n")
    with open(f"{T}/sam", "w") as sam:
        key = "printf b | iconv -t UTF-16LE | openssl dgst -md4 -provider legacy -r | cut -c1-32"
        sam.write(f"a:::{subprocess.check_output(key, shell=True, text=True).strip()}:::\n")
    server = Server(PORT, OTR_TEST_SAM=f"{T}/sam", WLOG_LEVEL="DEBUG")
    address()
    through_a_proxy()
    names()
    close_key(server)
    server.stop()
    udp()
    display.kill()
    done()


if __name__ == "__main__":
    main()
