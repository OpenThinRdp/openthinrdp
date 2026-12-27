"""site-key.sh install < update-key.asc | install-pq < update-key-mldsa.pem | show | show-pq

The public keys of the site for the updates and the settings, sent by the manager over SSH. Whoever comes in by SSH is
root already: this only checks what arrives and says what changed. "show" prints the fingerprint of the key in place, or
none."""

import base64
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import events, files, signed
from .sent import Refused, receive


def _openpgp(data: bytes) -> tuple[bytes, str]:
    if b"-----BEGIN PGP PUBLIC KEY BLOCK-----" not in data:
        raise Refused("not an armored OpenPGP public key")
    found = signed.openpgp_fingerprints(data)
    if len(found) > 1:  # each of them would be trusted, only one said
        raise Refused("more than one public key in it: send the key of the site alone")
    if found[:1] in ([], ["unknown"]):
        raise Refused("no version 4 public key in it")
    return data, found[0]


def _mldsa(data: bytes) -> tuple[bytes, str]:
    """Only the key itself goes in place, whatever came around it."""
    if not (key := signed.mldsa_key(data)):
        raise Refused("not an ML-DSA-65 public key")
    lines = re.findall(".{1,64}", base64.b64encode(key).decode())
    return "\n".join(
        ["-----BEGIN PUBLIC KEY-----", *lines, "-----END PUBLIC KEY-----", ""]
    ).encode(), signed.mldsa_fingerprint(data)


@dataclass(frozen=True)
class Half:
    """One of the two keys of the site."""

    name: str
    tag: str  # of its lines to the manager
    target: Path
    check: Callable[[bytes], tuple[bytes, str]]
    before: str  # the fingerprint of the key in place, or none


def _half(key: signed.Key, post_quantum: bool) -> Half:
    openpgp, mldsa = key.fingerprints
    if post_quantum:
        return Half("post-quantum site key", "-PQ", key.mldsa, _mldsa, mldsa or "none")
    return Half("site key", "", key.openpgp, _openpgp, openpgp or "none")


def _install(half: Half, sent: str) -> str:
    """The key sent, in place of the one there."""
    if os.getuid():
        raise Refused("run as root")
    data = sent.encode()
    if b"PRIVATE KEY" in data:
        raise Refused("a secret key: never on a device")
    data, fingerprint = half.check(data)
    if half.target.is_file() and half.target.read_bytes() == data:
        return f"{fingerprint} (already in place)"
    files.write(half.target, data)
    events.event(f"{half.name} of the updates: {fingerprint} (was {half.before}), sent by the manager")
    return fingerprint


def main(args: list[str]) -> int:
    action = args[0] if len(args) == 1 else ""
    if action not in ("install", "install-pq", "show", "show-pq"):
        print(f"usage: {__doc__}", file=sys.stderr)
        return 2
    try:
        half = _half(signed.site(), action.endswith("-pq"))
    except OSError as why:  # not "none"
        print(f"the key in place cannot be read: {why}", file=sys.stderr)
        return 1
    if action.startswith("show"):
        print(half.before)
        return 0
    return receive(lambda sent: _install(half, sent), 1 << 16, half.tag)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
