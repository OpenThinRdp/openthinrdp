"""What the project and the site sign: OpenPGP, and ML-DSA-65 (FIPS 204, post-quantum) beside it, so that a forgery
needs both broken.

<file>.sig is the OpenPGP signature. <file>.mldsa holds two lines: "OTR-MLDSA65 1", then the signature of the exact
bytes of <file> (3309 bytes, empty context) in base64. A device without the post-quantum key of whoever signs works on
OpenPGP alone. With it, a channel (updates of github or share, available, config, notice) takes a file without .mldsa
only until it has brought a good one: taking the .mldsa files away is no way back. SIGN_PQ=required never takes one
without."""

import base64
import hashlib
import re
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from . import conf, events, files, paths, shell

CHANNELS = ("github", "share", "available", "config", "notice")
MLDSA_START = bytes.fromhex("308207b2300b0609608648016503040312038207a100")  # an ML-DSA-65 public key in DER
MLDSA_KEY, MLDSA_SIGNATURE = 1974, 3309
# neither has two ways to take the same characters: the time grows with the file, not with its square
PEM = re.compile(r"-----BEGIN PUBLIC KEY-----([A-Za-z0-9+/=\s]*)-----END PUBLIC KEY-----")
# header lines, a blank one, base64
ARMOR = re.compile(r"-----BEGIN PGP PUBLIC KEY BLOCK-----((?:(?!-----BEGIN|-----END).)*)\n-----END", re.DOTALL)


SUFFIXES = ("", ".sig", ".mldsa")  # a file, and beside it its two signatures


def forget(file: Path) -> None:
    """The file and its signatures."""
    for suffix in SUFFIXES:
        Path(f"{file}{suffix}").unlink(missing_ok=True)


class Refused(Exception):
    """Why a signed file is not taken."""


class NotSigned(Refused):
    """Not even the OpenPGP signature is one of the keys."""


def _bytes(file: Path) -> bytes:
    """Empty when it is not there. OSError: it is, and cannot be read now: a key not read is not "no key"."""
    try:
        return file.read_bytes()
    except FileNotFoundError:
        return b""


def _length(data: bytes, at: int) -> tuple[int, int, int]:
    """Of the OpenPGP packet at AT: its tag, where its body starts and ends. ValueError: not a whole packet."""
    head = data[at]
    if not head & 0x80:
        raise ValueError("not a packet")
    if head & 0x40:  # the new format
        tag, first = head & 0x3F, data[at + 1]
        if first < 192:
            start, size = at + 2, first
        elif first < 224:
            start, size = at + 3, (first - 192 << 8) + data[at + 2] + 192
        elif first == 255:
            start, size = at + 6, int.from_bytes(data[at + 2 : at + 6])
        else:
            raise ValueError("partial length")
    else:
        tag, kind = head >> 2 & 0xF, head & 3
        if kind == 3:
            raise ValueError("indeterminate length")
        start = at + 1 + (1, 2, 4)[kind]
        size = int.from_bytes(data[at + 1 : start])
    if start + size > len(data):
        raise ValueError("cut short")
    return tag, start, start + size


def _dearmored(data: bytes) -> bytes:
    """Every block of an armored file, none left out; binary data as it is."""
    if not data.lstrip().startswith(b"-----BEGIN"):
        return data
    text = "\n".join(line.strip() for line in data.decode("ascii", "replace").split("\n"))
    # what follows the blank line, without the line of the checksum
    blocks = [re.sub(r"\n=[^\n]{4}\Z", "", block.partition("\n\n")[2]) for block in ARMOR.findall(text)]
    if len(blocks) != text.count("-----BEGIN") or not all(blocks):
        raise ValueError("a block that is not a public key")
    return b"".join(base64.b64decode(block) for block in blocks)


def openpgp_fingerprints(data: bytes) -> list[str]:
    """Of every main key in DATA, in armor or not; "unknown", which equals no fingerprint, for one that is not version
    4. None at all when DATA is not whole OpenPGP."""
    found, at = [], 0
    try:
        data = _dearmored(data)
        while at < len(data):
            tag, start, at = _length(data, at)
            if tag == 6:
                body = data[start:at]
                # SHA-1 is what the fingerprint of an OpenPGP v4 key is (RFC 4880)
                # nosemgrep: python.lang.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
                digest = hashlib.sha1(b"\x99" + len(body).to_bytes(2) + body).hexdigest().upper()
                found.append(digest if body[:1] == b"\x04" else "unknown")
    except (IndexError, ValueError, OverflowError):
        return []
    return found


def openpgp_fingerprint(data: bytes) -> str:
    """Of the first main key; "" when there is none to tell."""
    first = openpgp_fingerprints(data)[:1]
    return first[0] if first and first[0] != "unknown" else ""


def mldsa_key(data: bytes) -> bytes:
    """The DER of the ML-DSA-65 public key in a PEM file; empty when it is not one."""
    found = PEM.search(data.decode("ascii", "replace"))
    try:
        der = base64.b64decode("".join(found[1].split())) if found else b""
    except ValueError:
        return b""
    return der if len(der) == MLDSA_KEY and der.startswith(MLDSA_START) else b""


def mldsa_fingerprint(data: bytes) -> str:
    der = mldsa_key(data)
    return hashlib.sha256(der).hexdigest().upper() if der else ""


def _exists(file: Path) -> bool:
    """OSError: it cannot be told now, which is not "no"."""
    try:
        file.stat()
    except FileNotFoundError:
        return False
    return True


@dataclass(frozen=True)
class Key:
    """The two public keys of one signer."""

    owner: str
    openpgp: Path
    mldsa: Path

    @property
    def there(self) -> bool:
        return bool(_bytes(self.openpgp))

    @property
    def post_quantum(self) -> bool:
        return bool(mldsa_key(_bytes(self.mldsa)))

    @property
    def fingerprints(self) -> tuple[str, str]:
        return openpgp_fingerprint(_bytes(self.openpgp)), mldsa_fingerprint(_bytes(self.mldsa))

    def signed(self, file: Path) -> bool:
        return self.there and shell.succeeds("sqv", "--keyring", self.openpgp, f"{file}.sig", file)

    def signed_mldsa(self, file: Path) -> bool:
        lines = files.lines(_bytes(Path(f"{file}.mldsa"))[:8192].decode("ascii", "replace"))
        try:
            signature = base64.b64decode(lines[1], validate=True) if lines[0] == "OTR-MLDSA65 1" else b""
        except (IndexError, ValueError):
            return False
        if len(signature) != MLDSA_SIGNATURE:
            return False
        with tempfile.NamedTemporaryFile() as raw:
            raw.write(signature)
            raw.flush()
            return shell.succeeds(
                "openssl",
                "pkeyutl",
                "-verify",
                "-pubin",
                "-inkey",
                self.mldsa,
                "-rawin",
                "-in",
                file,
                "-sigfile",
                raw.name,
            )


def project(programs: Path = paths.HOME) -> Key:
    """In the image and in the updates."""
    keys = programs / "keys"
    return Key("the project", keys / "openthinrdp-release.asc", keys / "openthinrdp-release-mldsa.pem")


def site() -> Key:
    """Sent by the manager, or built into the image."""
    return Key("the site", paths.ETC / "update-key.asc", paths.ETC / "update-key-mldsa.pem")


def _required(channel: str) -> Path:
    return paths.STATE / f"pq-required.{channel}"


def required() -> list[str]:
    """The channels that take nothing without a post-quantum signature."""
    return [channel for channel in CHANNELS if _required(channel).exists()]


def verify(channel: str, file: Path, keys: Sequence[Key]) -> None:
    """FILE is signed by one of the keys, with both halves of the same signer; Refused says why not."""
    try:
        _verify(channel, file, keys)
    except OSError as why:
        raise Refused(f"its signature cannot be checked now: {why}") from why


def _verify(channel: str, file: Path, keys: Sequence[Key]) -> None:
    signer = next((key for key in keys if key.signed(file)), None)
    if not signer:
        raise NotSigned(f"not signed with the key of {' or of '.join(dict.fromkeys(key.owner for key in keys))}")
    always = conf.Layers().get("SIGN_PQ") == "required"
    if not signer.post_quantum:
        if always:
            raise Refused("SIGN_PQ=required but this device has no post-quantum key")
    elif _exists(Path(f"{file}.mldsa")):
        if not signer.signed_mldsa(file):
            raise Refused("its post-quantum signature (.mldsa) is not good")
        if not _required(channel).exists():
            _required(channel).touch()
            events.event(f"post-quantum signature ({channel}): a good one found, required from now on")
    elif always:
        raise Refused("no post-quantum signature (.mldsa), SIGN_PQ=required")
    elif _exists(_required(channel)):
        raise Refused("no post-quantum signature (.mldsa), and this device has had good ones")
