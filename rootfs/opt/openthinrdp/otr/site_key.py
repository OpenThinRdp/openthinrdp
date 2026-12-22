"""site-key.sh install < update-key.asc | install-pq < update-key-mldsa.pem | show | show-pq

The public keys of the site for the updates and the settings, sent by the manager over SSH. Whoever comes in by SSH is root already:
this only checks what arrives and says what changed. "show" prints the fingerprint of the key in place, or none.
"""
import base64
import os
import re
import sys

from . import files, signed
from .events import event


class Refused(Exception):
    """Why the key is not taken."""


def _openpgp(data: bytes) -> tuple[bytes, str]:
    if b"-----BEGIN PGP PUBLIC KEY BLOCK-----" not in data:
        raise Refused("not an armored OpenPGP public key")
    if not (fingerprint := signed.openpgp_fingerprint(data)):
        raise Refused("no version 4 public key in it")
    return data, fingerprint


def _mldsa(data: bytes) -> tuple[bytes, str]:
    """Only the key itself goes in place, whatever came around it."""
    if not (key := signed.mldsa_key(data)):
        raise Refused("not an ML-DSA-65 public key")
    lines = re.findall(".{1,64}", base64.b64encode(key).decode())
    return "\n".join(["-----BEGIN PUBLIC KEY-----", *lines, "-----END PUBLIC KEY-----", ""]).encode(), signed.mldsa_fingerprint(data)


def main(args: list[str]) -> int:
    key, action = signed.site(), args[0] if len(args) == 1 else ""
    post_quantum = action.endswith("-pq")
    before = key.fingerprints[post_quantum] or "none"
    if action.startswith("show"):
        print(before)
        return 0
    if action not in ("install", "install-pq"):
        print(f"usage: {__doc__}")
        return 2
    target, check, tag, name = ((key.mldsa, _mldsa, "-PQ", "post-quantum site key") if post_quantum
                                else (key.openpgp, _openpgp, "", "site key"))
    try:
        if os.getuid():
            raise Refused("run as root")
        data = sys.stdin.buffer.read(1 << 16)
        if b"PRIVATE KEY" in data:
            raise Refused("a secret key: never on a device")
        data, fingerprint = check(data)
        if target.is_file() and target.read_bytes() == data:
            print(f"OK{tag}={fingerprint} (already in place)")
            return 0
        files.write(target, data.decode(files.ENCODING, files.ERRORS))
    except (Refused, OSError) as why:
        print(f"ERROR{tag}={why}")
        return 1
    event(f"{name} of the updates: {fingerprint} (was {before}), sent by the manager")
    print(f"OK{tag}={fingerprint}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
