#!/usr/bin/python3
# The fingerprints of the main (primary) keys in an OpenPGP key file, armored (.asc) or binary (.gpg), one per line,
# upper case. No gpg on the device (apt checks with sqv): the packets are read here. A key that is not version 4 prints
# "unknown", which no pinned fingerprint equals. Used by bro_key_ok (lib/browsers.sh). Usage: pgp-fpr.py FILE
import base64, hashlib, sys


def packets(d):
    i = 0
    while i < len(d):
        b = d[i]
        i += 1
        if not b & 0x80:
            raise ValueError("not a packet")
        if b & 0x40:  # new format
            tag = b & 0x3F
            l = d[i]
            i += 1
            if l >= 224 and l < 255:
                raise ValueError("partial length")
            if l >= 192 and l < 224:
                l = ((l - 192) << 8) + d[i] + 192
                i += 1
            elif l == 255:
                l = int.from_bytes(d[i : i + 4], "big")
                i += 4
        else:  # old format
            tag = (b >> 2) & 15
            t = b & 3
            if t == 3:
                raise ValueError("indeterminate length")
            n = (1, 2, 4)[t]
            l = int.from_bytes(d[i : i + n], "big")
            i += n
        if i + l > len(d):
            raise ValueError("cut short")
        yield tag, d[i : i + l]
        i += l


def main():
    d = open(sys.argv[1], "rb").read()
    if d.lstrip().startswith(b"-----BEGIN"):
        # one or more armored blocks (a file may hold several keys): all of them are read, none skipped
        out = b""
        body = []
        on = hdr = False
        for line in d.decode("ascii", "replace").splitlines():
            line = line.strip()
            if line.startswith("-----BEGIN"):
                body = []
                on = False
                hdr = True
                continue
            if line.startswith("-----END"):
                out += base64.b64decode("".join(body))
                on = hdr = False
                continue
            if hdr and not line:  # the blank line after the armor headers
                hdr = False
                on = True
                continue
            if on and not line.startswith("="):  # the CRC line starts with =
                body.append(line)
        d = out
    for tag, p in packets(d):
        if tag != 6:
            continue
        if p[0] == 4:
            print(hashlib.sha1(b"\x99" + len(p).to_bytes(2, "big") + p).hexdigest().upper())
        else:
            print("unknown")


try:
    main()
except Exception:
    sys.exit(1)
