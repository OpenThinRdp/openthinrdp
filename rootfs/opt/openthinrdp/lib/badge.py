#!/usr/bin/python3
# badge.py FILE [VID:PID...]: the badge readers of the device, taken for the kiosk (kiosk-signin.sh badge_watch).
# Most badge readers (RFID 125 kHz and 13.56 MHz, ID card readers) are keyboards: they type the number of the badge
# and Enter. Taken here (EVIOCGRAB), their keys reach nobody else: a badge shown during a session never types into a
# program of Windows, and at the sign-in screen it does not land in the field that has the focus. Each number is
# written into FILE (replaced whole, mode 600): the sign-in screen and the session read it from there.
# The readers: the USB ids given, else the input devices that call themselves so (RFID, ID card, IC reader, badge in
# their name, and not "keyboard": the grab takes a whole device, so a keyboard with a card reader built in is never
# taken by its name, only by its USB id; a QR or barcode reader, for the QR cards of the manager, only by its USB id: the barcode reader of a till
# keeps typing into Windows). Looked for again every 5 seconds: a reader plugged in later is taken too. Runs as the
# kiosk account (group input). Only digits and letters are kept, at most 64; a number shorter than 4 is a stray key,
# dropped.
import fcntl
import glob
import os
import re
import select
import struct
import sys
import tempfile
import time

EVIOCGRAB = 0x40044590
EV_KEY = 1
EVENT = struct.Struct("llHHi")
NAMES = re.compile(r"rfid|id ?card|ic ?reader|id&ic|badge|125 ?khz|13\.56 ?mhz", re.I)
NOT_NAMES = re.compile(r"keyboard|tastiera|clavier|teclado|toetsenbord", re.I)
# the key codes of a reader (it types as a US keyboard): the digits, the letters, the keypad
KEYS = {2 + i: c for i, c in enumerate("1234567890")}
KEYS.update({k: c for k, c in zip((16, 17, 18, 19, 20, 21, 22, 23, 24, 25), "qwertyuiop")})
KEYS.update({k: c for k, c in zip((30, 31, 32, 33, 34, 35, 36, 37, 38), "asdfghjkl")})
KEYS.update({k: c for k, c in zip((44, 45, 46, 47, 48, 49, 50), "zxcvbnm")})
KEYS.update({79: "1", 80: "2", 81: "3", 75: "4", 76: "5", 77: "6", 71: "7", 72: "8", 73: "9", 82: "0"})
ENTER = (28, 96)


def read(p):
    try:
        with open(p) as f:
            return f.read().strip()
    except OSError:
        return ""


def readers(ids, sysdir="/sys/class/input"):
    """The event devices of the readers: /dev/input/eventN, by the USB id given or by their name."""
    out = []
    for d in sorted(glob.glob(sysdir + "/event*")):
        dev = d + "/device"
        vid, pid = read(dev + "/id/vendor").lower(), read(dev + "/id/product").lower()
        name = read(dev + "/name")
        if (ids and f"{vid}:{pid}" in ids) or (not ids and NAMES.search(name) and not NOT_NAMES.search(name)):
            out.append("/dev/input/" + os.path.basename(d))
    return out


def write(path, code):
    # a new file of mode 600 with a name nobody can guess (O_EXCL, no link followed), then renamed over FILE
    fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + ".", dir=os.path.dirname(path) or ".")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(code + "\n")
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def feed(buf, data):
    """The badge numbers typed in the input_event records of data; buf holds the keys typed so far (kept between calls)."""
    out = []
    for i in range(0, len(data) - EVENT.size + 1, EVENT.size):
        _, _, typ, code, value = EVENT.unpack_from(data, i)
        if typ != EV_KEY or value != 1:
            continue
        if code in ENTER:
            if len(buf) >= 4:
                out.append("".join(buf))
            buf.clear()
        elif code in KEYS and len(buf) < 64:
            buf.append(KEYS[code])
    return out


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: badge.py FILE [VID:PID...]")
    path = sys.argv[1]
    ids = {a.lower() for a in sys.argv[2:] if re.fullmatch(r"[0-9a-fA-F]{4}:[0-9a-fA-F]{4}", a)}
    open_ = {}   # path -> (fd, typed so far)
    last = 0.0
    while True:
        if time.monotonic() - last >= 5:
            last = time.monotonic()
            for p in readers(ids):
                if p in open_:
                    continue
                try:
                    fd = os.open(p, os.O_RDONLY | os.O_NONBLOCK)
                except OSError:
                    continue
                try:
                    fcntl.ioctl(fd, EVIOCGRAB, 1)
                except OSError:
                    os.close(fd)      # taken by another program: tried again at the next look
                    continue
                open_[p] = (fd, [])
        if not open_:
            time.sleep(5)
            continue
        ready, _, _ = select.select([v[0] for v in open_.values()], [], [], 5)
        for p, (fd, buf) in list(open_.items()):
            if fd not in ready:
                continue
            try:
                data = os.read(fd, EVENT.size * 64)
            except OSError:
                os.close(fd)
                del open_[p]          # unplugged: looked for again
                continue
            for number in feed(buf, data):
                try:
                    write(path, number)
                except OSError as e:      # disk full, folder gone: say so and keep reading, the next badge may work
                    print("badge.py: cannot write %s: %s" % (path, e), file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
