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

from . import conf, events, paths, shell

CHANNELS = ("github", "share", "available", "config", "notice")
MLDSA_START = bytes.fromhex("308207b2300b0609608648016503040312038207a100")  # an ML-DSA-65 public key in DER
MLDSA_KEY, MLDSA_SIGNATURE = 1974, 3309
PEM = re.compile(r"-----BEGIN PUBLIC KEY-----\s+([A-Za-z0-9+/=\s]+?)\s*-----END PUBLIC KEY-----")
ARMOR = re.compile(
    r"-----BEGIN PGP PUBLIC KEY BLOCK-----\n(?:[^\n]+\n)*\s*\n(.+?)\n(?:=[^\n]{4}\n)?-----END", re.DOTALL
)


class Refused(Exception):
    """Why a signed file is not taken."""


class NotSigned(Refused):
    """Not even the OpenPGP signature is one of the keys."""


def _bytes(file: Path) -> bytes:
    try:
        return file.read_bytes()
    except OSError:
        return b""


def openpgp_fingerprint(data: bytes) -> str:
    """Of the first key, a version 4 public key, in armor or not; "" when there is none."""
    try:
        if armored := ARMOR.search(data.decode("ascii", "replace").replace("\r", "")):
            data = base64.b64decode(armored[1])
        head, first = data[0], data[1]
        if head & 0x40:
            tag = head & 0x3F
            start, size = (
                (2, first)
                if first < 192
                else (3, (first - 192 << 8) + data[2] + 192)
                if first < 224
                else (6, int.from_bytes(data[2:6]))
            )
        else:
            tag, width = head >> 2 & 0xF, (1, 2, 4)[head & 3]
            start, size = 1 + width, int.from_bytes(data[1 : 1 + width])
        body = data[start : start + size]
    except (IndexError, ValueError):
        return ""
    return (
        hashlib.sha1(b"\x99" + len(body).to_bytes(2) + body).hexdigest().upper()
        if tag == 6 and body[:1] == b"\x04"
        else ""
    )


def mldsa_key(data: bytes) -> bytes:
    """The DER of the ML-DSA-65 public key in a PEM file; empty when it is not one."""
    found = PEM.search(data.decode("ascii", "replace"))
    try:
        der = base64.b64decode(found[1]) if found else b""
    except ValueError:
        return b""
    return der if len(der) == MLDSA_KEY and der.startswith(MLDSA_START) else b""


def mldsa_fingerprint(data: bytes) -> str:
    der = mldsa_key(data)
    return hashlib.sha256(der).hexdigest().upper() if der else ""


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
        lines = _bytes(Path(f"{file}.mldsa"))[:8192].decode("ascii", "replace").splitlines()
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
    signer = next((key for key in keys if key.signed(file)), None)
    if not signer:
        raise NotSigned(f"not signed with the key of {' or of '.join(dict.fromkeys(key.owner for key in keys))}")
    always = conf.Layers().get("SIGN_PQ") == "required"
    if not signer.post_quantum:
        if always:
            raise Refused("SIGN_PQ=required but this device has no post-quantum key")
    elif Path(f"{file}.mldsa").exists():
        if not signer.signed_mldsa(file):
            raise Refused("its post-quantum signature (.mldsa) is not good")
        if not _required(channel).exists():
            _required(channel).touch()
            events.event(f"post-quantum signature ({channel}): a good one found, required from now on")
    elif always:
        raise Refused("no post-quantum signature (.mldsa), SIGN_PQ=required")
    elif _required(channel).exists():
        raise Refused("no post-quantum signature (.mldsa), and this device has had good ones")
