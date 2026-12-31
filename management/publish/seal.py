#!/usr/bin/env -S python3 -I
"""The second pair of signatures of the list of the licences (otr/licensing.py): its lines are put into the list, in
place of those there were. The other lines are never touched, and only a list signed with the licence key is taken.

    seal.py KEYS FOLDER [--at SECONDS]

KEYS holds openthinrdp-license.asc and openthinrdp-license-mldsa.pem (the public halves of the licence key),
license-2.key and license-2-mldsa.key (secret) and their public halves openthinrdp-license-2.pem and
openthinrdp-license-2-mldsa.pem. FOLDER holds active.txt, active.txt.sig and active.txt.mldsa. --at: another moment
than now, for the tests. It needs sqv and OpenSSL 3.5 or later."""

import argparse
import base64
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HEADER = "OTR-ACTIVE 4"
NUMBER = b"OTRSEQN1"
PART = b"OTRSL4"
KEY = hashlib.sha256(f"{HEADER} key".encode()).hexdigest()
ENTRY = re.compile(r"[0-9a-f]{64}")
PAIR = (
    ("license-2.key", "openthinrdp-license-2.pem", 64),
    ("license-2-mldsa.key", "openthinrdp-license-2-mldsa.pem", 3309),
)
STEP = 24  # bytes of the second part in a line


class Refused(Exception):
    """Why the list is left as it is."""


def openssl(*arguments: object, stdin: bytes | None = None) -> bytes:
    command = ["openssl", *map(str, arguments)]
    done = subprocess.run(command, input=stdin, capture_output=True, check=False)
    if done.returncode:
        raise Refused(f"openssl {arguments[0]} failed")
    return done.stdout


def cipher(way: str, data: bytes) -> bytes:
    return openssl("enc", way, "-aes-256-ecb", "-nopad", "-K", KEY, stdin=data)


def covered_of(text: str) -> list[str]:
    """The lines of the list TEXT that the signatures of its file cover: all but those of the second part."""
    lines = text.split("\n")
    if lines[0] != HEADER or lines[-1] or not all(ENTRY.fullmatch(line) for line in lines[1:-1]):
        raise Refused("not a list of licences")
    clear = cipher("-d", bytes.fromhex("".join(lines[1:-1])))
    rows = [(line, clear[32 * at : 32 * at + 32]) for at, line in enumerate(lines[1:-1])]
    covered = [line for line, row in rows if not row.startswith(PART)]
    if sum(row.startswith(NUMBER) for _, row in rows) != 1 or covered != sorted(covered):
        raise Refused("not a list of licences")
    return covered


def check_signed(keys: Path, folder: Path, text: bytes, room: Path) -> None:
    """TEXT has the two signatures of the licence key that are in FOLDER."""
    file = room / "active.txt"
    file.write_bytes(text)
    done = subprocess.run(
        ["sqv", "--keyring", keys / "openthinrdp-license.asc", folder / "active.txt.sig", file],
        capture_output=True,
        check=False,
    )
    head, _, body = (folder / "active.txt.mldsa").read_text(encoding="ascii").partition("\n")
    if done.returncode or head != "OTR-MLDSA65 1":
        raise Refused("the list is not signed with the licence key")
    (room / "signature").write_bytes(base64.b64decode(body.strip(), validate=True))
    openssl(
        "pkeyutl", "-verify", "-pubin", "-inkey", keys / "openthinrdp-license-mldsa.pem",
        "-rawin", "-in", file, "-sigfile", room / "signature",
    )  # fmt: skip


def second_part(keys: Path, text: bytes, moment: int, room: Path) -> bytes:
    """The moment and the two signatures, each checked with the public half the clients have."""
    message = room / "message"
    message.write_bytes(f"{HEADER}\0".encode() + hashlib.sha256(text).digest() + moment.to_bytes(8))
    part = moment.to_bytes(8)
    for private, public, size in PAIR:
        made = room / "made"
        openssl("pkeyutl", "-sign", "-inkey", keys / private, "-rawin", "-in", message, "-out", made)
        openssl("pkeyutl", "-verify", "-pubin", "-inkey", keys / public, "-rawin", "-in", message, "-sigfile", made)
        if made.stat().st_size != size:
            raise Refused("unexpected signature length")
        part += made.read_bytes()
    return part


def lines_of(part: bytes) -> list[str]:
    """PART cut into lines like the others, each with its place."""
    clear = b""
    for place in range((len(part) + STEP - 1) // STEP):
        piece = part[STEP * place : STEP * (place + 1)]
        clear += PART + place.to_bytes(2) + piece + os.urandom(STEP - len(piece))
    sealed = cipher("-e", clear).hex()
    return [sealed[at : at + 64] for at in range(0, len(sealed), 64)]


def seal(keys: Path, folder: Path, moment: int) -> None:
    listed = folder / "active.txt"
    covered = covered_of(listed.read_bytes().decode("ascii", "replace"))
    text = "".join(f"{line}\n" for line in (HEADER, *covered)).encode("ascii")
    with tempfile.TemporaryDirectory() as made:
        room = Path(made)
        check_signed(keys, folder, text, room)
        lines = sorted(covered + lines_of(second_part(keys, text, moment, room)))
    new = folder / "active.txt.new"
    new.write_bytes("".join(f"{line}\n" for line in (HEADER, *lines)).encode("ascii"))
    new.replace(listed)


def main() -> int:
    said = argparse.ArgumentParser(prog="seal.py")
    said.add_argument("keys", type=Path)
    said.add_argument("folder", type=Path)
    said.add_argument("--at", type=int)
    options = said.parse_args()
    try:
        seal(options.keys, options.folder, int(time.time()) if options.at is None else options.at)
    except (Refused, OSError, ValueError) as why:
        print(why, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
