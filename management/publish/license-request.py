"""The request of a customer, checked, and license.json made from it (add-license.sh, which signs it).

    python3 -I license-request.py --request FILE --keys FOLDER --serial HEX --issued DAY --out license.json
        [--name TEXT] [--only signin,...]

The request, as the manager writes it:
    OTR-LICENCE-REQUEST 2
    site=<40 hex digits, upper case: the fingerprint of the OpenPGP key of the site>
    modules=<ids, comma separated>
    manager=<version>
    x25519=<base64 of the DER of the public key>
    mlkem768=<base64 of the DER of the public key>
    pubkey=<base64 of the OpenPGP public key of the site, binary>
    sig=<base64 of the binary detached OpenPGP signature>
It is read from its first line to "sig=": what a mail has before and after is left aside. The customer pastes it in the
text of a mail, which may break the long lines: within the request a line that does not start with one of those names
and "=" goes on the one before, and the spaces and CR at the ends of a line are taken away (none of the values has
spaces). The signature is of the lines before "sig=" so put together, from the first one, each ended by LF. pubkey must
hold one primary key, the one "site=" names, and the signature must be of it (or of its signing subkey): a key of
encryption put in on the way does not pass.

The key of each module, <keys folder>/<id>.key (64 hex digits), is wrapped for the site (otr/licensing.py ignores it,
the manager opens it):
    "OTRW1" | X25519 public of one use (32) | ML-KEM-768 ciphertext (1088) | nonce (12) | AES-256-GCM of the key | tag
    key of AES = HKDF-SHA256(ikm: secret of ML-KEM | secret of X25519, no salt,
                             info: "OTR module key 1" | 0 | module | 0 | X25519 of one use | ciphertext)
    authenticated with it: "OTRW1" | module | 0 | ID of the site
ML-KEM is of OpenSSL 3.5, the rest of python3-cryptography: no secret is ever on a command line.

Prints "<site> <module>..." of the licence made. Exit 2 and one line saying why when it is not made: nothing written."""

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

HEADER = "OTR-LICENCE-REQUEST 2"
FIELDS = ("site", "modules", "manager", "x25519", "mlkem768", "pubkey", "sig")
MODULE = re.compile(r"[a-z][a-z0-9-]*")
# the DER of a SubjectPublicKeyInfo up to the key, and the whole length of it
X25519_DER = bytes.fromhex("302a300506032b656e032100"), 44
MLKEM_DER = bytes.fromhex("308204b2300b0609608648016503040402038204a100"), 1206
MAGIC = b"OTRW1"
BASE64 = re.compile(rb"[A-Za-z0-9+/=]*")
HINT = "if it was pasted in the text of a mail, ask for it as an attached file"


class Refused(Exception):
    """Why no licence is made."""


def unfolded(lines: list[bytes]) -> tuple[list[bytes], list[bytes]]:
    """The lines of the request from the first one to "sig=", those a mail broke put together; and what follows."""
    starts = tuple(f"{name}=".encode() for name in FIELDS)
    found = lines[:1]
    for number, line in enumerate(lines[1:], 1):
        if not line.startswith(starts):
            found[-1] += line
            continue
        found.append(line)
        if line.startswith(b"sig="):
            return found, lines[number + 1 :]
    return found, []


def endings(line: bytes, after: list[bytes]) -> list[str]:
    """What "sig=" may hold: its line alone, or with the base64 lines that follow (a mail broke it). Where it ends
    nothing says: the signature that verifies does."""
    found = [line.removeprefix(b"sig=")]
    for more in after:
        if not BASE64.fullmatch(more):
            break
        if more:
            found.append(found[-1] + more)
    return [value.decode("ascii", "replace") for value in found]


def parsed(data: bytes) -> tuple[dict[str, str], bytes, list[str]]:
    """The fields of the request, the bytes its signature is of, and what the signature may be."""
    lines = [line.strip() for line in data.removeprefix(b"\xef\xbb\xbf").split(b"\n")]
    first = next((n for n, line in enumerate(lines) if line.startswith(b"OTR-LICENCE-REQUEST ")), None)
    if first is None:
        raise Refused("not a licence request: no OTR-LICENCE-REQUEST line (saved as UTF-8 text?)")
    if lines[first] != HEADER.encode():
        said = lines[first].decode("ascii", "replace")[:40]
        raise Refused(f'"{said}": only version 2 is taken, the customer must update the manager and ask again')
    block, after = unfolded(lines[first:])
    found = {}
    for name, line in zip(FIELDS, block[1:], strict=False):
        key, separator, value = line.partition(b"=")
        if key != name.encode() or not separator or not value or not value.isascii():
            raise Refused(f'malformed request: the line "{name}=" is missing or out of place')
        found[name] = value.decode("ascii")
    if len(block) != len(FIELDS) + 1:
        raise Refused("malformed request: it is cut short")
    del found["sig"]  # what it may hold is told apart
    return found, b"".join(line + b"\n" for line in block[:-1]), endings(block[-1], after)


def decoded(name: str, value: str) -> bytes:
    try:
        return base64.b64decode(value, validate=True)
    except ValueError:
        raise Refused(f"malformed request: {name}= is not base64 ({HINT})") from None


def public_key(fields: dict[str, str], name: str, form: tuple[bytes, int]) -> bytes:
    der = decoded(name, fields[name])
    if not der.startswith(form[0]) or len(der) != form[1]:
        raise Refused(f"malformed request: {name}= is not a public key of that kind ({HINT})")
    return der


def checked(fields: dict[str, str], text: bytes, signatures: list[str], room: Path) -> None:
    """The key in the request is the one of the site, and it signed these lines. In a keyring of its own."""
    home = room / "gnupg"
    home.mkdir(mode=0o700)
    (room / "key").write_bytes(decoded("pubkey", fields["pubkey"]))
    (room / "text").write_bytes(text)
    gpg = ["gpg", "--homedir", str(home), "--batch", "--no-autostart"]
    environment = os.environ | {"GNUPGHOME": str(home)}

    def run(*arguments: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run([*gpg, *arguments], capture_output=True, env=environment, check=False)

    shown = run("--with-colons", "--show-keys", str(room / "key"))
    records = [line.split(":") for line in shown.stdout.decode("utf-8", "replace").splitlines()]
    kinds = [record[0] for record in records]
    fingerprints = [record[9] for record in records if record[0] == "fpr"]
    if shown.returncode or kinds.count("pub") != 1 or "sec" in kinds or not fingerprints:
        raise Refused(f"malformed request: pubkey= is not one OpenPGP public key ({HINT})")
    if fingerprints[0] != fields["site"]:
        raise Refused(f"the key in the request is of another site: {fingerprints[0]}, not {fields['site']}")
    if run("--import", str(room / "key")).returncode:
        raise Refused("malformed request: gpg does not take the key in pubkey=")

    def good(signature: str) -> bool:
        (room / "sig").write_bytes(decoded("sig", signature))
        done = run("--status-fd", "1", "--verify", str(room / "sig"), str(room / "text"))
        status = [line.split() for line in done.stdout.decode("utf-8", "replace").splitlines()]
        said = [word[1] for word in status if len(word) > 1]
        # the last word of VALIDSIG is the primary key, also when a subkey of it signed
        signers = [word[-1] for word in status if len(word) > 2 and word[1] == "VALIDSIG"]
        return not done.returncode and "GOODSIG" in said and signers == [fields["site"]]

    whole = [value for value in signatures if len(value) % 4 == 0]
    if not whole:
        raise Refused(f"malformed request: sig= is not base64 ({HINT})")
    if not any(good(value) for value in whole):
        why = "changed on the way, or not signed by the site"
        raise Refused(f"the signature of the request is not good: {why} ({HINT})")


def chosen(said: str, only: str | None) -> list[str]:
    """The modules of the licence: those the request asks for, or those of them named in ONLY."""
    asked = said.split(",")
    if not all(MODULE.fullmatch(module) for module in asked):
        raise Refused("malformed request: modules= is not a list of ids")
    if only is None:
        return sorted(set(asked))
    wanted = only.split(",")
    for module in wanted:
        if module not in asked:
            raise Refused(f'the request does not ask for the module "{module}" (it asks for: {said})')
    return sorted(set(wanted))


def module_key(folder: Path, module: str) -> bytes:
    file = folder / f"{module}.key"
    try:
        text = file.read_bytes().strip()
    except OSError as why:
        raise Refused(f"no key of the module {module}: {file} ({why.strerror})") from None
    if not re.fullmatch(rb"[0-9a-fA-F]{64}", text):
        raise Refused(f"the key of the module {module} is not 64 hex digits: {file}")
    return bytes.fromhex(text.decode("ascii"))


def encapsulated(mlkem: bytes, room: Path) -> tuple[bytes, bytes]:
    """ML-KEM-768: the secret, and the ciphertext that gives it to the holder of the private key."""
    public, cipher, secret = room / "mlkem.der", room / "cipher", room / "secret"
    public.write_bytes(mlkem)
    command = ["openssl", "pkeyutl", "-encap", "-pubin", "-keyform", "DER", "-inkey", str(public)]
    done = subprocess.run([*command, "-out", str(cipher), "-secret", str(secret)], capture_output=True, check=False)
    if done.returncode:
        raise Refused("mlkem768= is not a key OpenSSL can use (OpenSSL 3.5 or later is needed)")
    shared, sent = secret.read_bytes(), cipher.read_bytes()
    secret.unlink()
    return shared, sent


def wrapped(key: bytes, module: str, site: str, to: tuple[bytes, bytes], room: Path) -> bytes:
    """KEY, the one of MODULE, for the site whose public keys (DER: X25519, ML-KEM-768) are TO."""
    shared, cipher = encapsulated(to[1], room)
    once = X25519PrivateKey.generate()
    point = once.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    try:
        shared += once.exchange(X25519PublicKey.from_public_bytes(to[0][len(X25519_DER[0]) :]))
    except ValueError:
        raise Refused("x25519= is not a key that can be used") from None
    info = b"OTR module key 1\0" + module.encode() + b"\0" + point + cipher
    aes = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(shared)
    nonce = os.urandom(12)
    bound = MAGIC + module.encode() + b"\0" + site.encode()
    return MAGIC + point + cipher + nonce + AESGCM(aes).encrypt(nonce, key, bound)


def licence(said: argparse.Namespace, room: Path) -> dict[str, Any]:
    fields, text, signatures = parsed(Path(said.request).read_bytes())
    site = fields["site"]
    if not re.fullmatch(r"[0-9A-F]{40}", site):
        raise Refused("malformed request: site= is not 40 upper case hex digits")
    to = public_key(fields, "x25519", X25519_DER), public_key(fields, "mlkem768", MLKEM_DER)
    checked(fields, text, signatures, room)
    modules = chosen(fields["modules"], said.only)
    keys = {module: module_key(Path(said.keys), module) for module in modules}
    sealed = {m: base64.b64encode(wrapped(keys[m], m, site, to, room)).decode("ascii") for m in modules}
    made = {"v": 1, "serial": said.serial, "site": site, "modules": modules, "issued": said.issued}
    return made | ({"name": said.name} if said.name else {}) | {"key": sealed}


def main() -> None:
    options = argparse.ArgumentParser()
    for name in ("request", "keys", "serial", "issued", "out"):
        options.add_argument(f"--{name}", required=True)
    options.add_argument("--name")
    options.add_argument("--only")
    said = options.parse_args()
    try:
        with tempfile.TemporaryDirectory() as room:
            made = licence(said, Path(room))
    except (Refused, OSError) as why:
        print(why, file=sys.stderr)
        sys.exit(2)
    Path(said.out).write_text(json.dumps(made, ensure_ascii=False) + "\n", encoding="utf-8")
    print(made["site"], *made["modules"])


if __name__ == "__main__":
    main()
