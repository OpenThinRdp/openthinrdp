"""A secret of the files of the management folder, encrypted for the devices that take it (docs/configuration.md):

    otr1:<id>.<envelope>[,<id>.<envelope>...]

One envelope for each who may open it: RSA-OAEP (SHA-256) of "<KEY>\\n<secret>" with its RSA key of 3072 bits, in
base64; <id> is the start of the SHA-256 of the modulus of that key. The key of a device is made here, stays in the TPM
when there is one (secret.py) and only its modulus goes out, in the status (SECRETS_KEY): the manager encrypts for the
devices that say it. OpenSSL does the work, the private key and the secrets never on a command line."""

import base64
import binascii
import hashlib

from . import events, files, paths, secret, shell

PREFIX = "otr1:"
BITS = 3072
ENVELOPE = BITS // 8  # bytes
OAEP = ("-pkeyopt", "rsa_padding_mode:oaep", "-pkeyopt", "rsa_oaep_md:sha256", "-pkeyopt", "rsa_mgf1_md:sha256")


def is_sealed(value: str) -> bool:
    return value.startswith(PREFIX)


def key_id(modulus: bytes) -> str:
    return hashlib.sha256(modulus).hexdigest()[:16]


def modulus() -> bytes | None:
    """The public key of this device. None: no key, or it cannot be read now."""
    said = shell.run("openssl", "rsa", "-in", secret.SETTINGS_KEY.path(), "-noout", "-modulus")
    name, _, number = said.stdout.strip().partition("=")
    if said.returncode or name != "Modulus":
        return None
    try:
        return bytes.fromhex(number)
    except ValueError:
        return None


def public_key() -> str | None:
    """What the status says (SECRETS_KEY), the key made the first time. A key there that the TPM does not give back now
    is never made again over it."""
    if not secret.SETTINGS_KEY.unreadable() and secret.SETTINGS_KEY.read() is None:
        made = shell.run("openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", f"rsa_keygen_bits:{BITS}")
        if made.returncode or not made.stdout or not secret.SETTINGS_KEY.keep(made.stdout):
            events.once(paths.STATE / "secrets-key-failed", "failed", "secrets: the key of this device was not made")
            return None
    number = modulus()
    return base64.b64encode(number).decode() if number else None


def _envelope(value: str, mine: str) -> bytes | None:
    for one in value.removeprefix(PREFIX).split(","):
        who, _, text = one.partition(".")
        if who == mine:
            try:
                data = base64.b64decode(text, validate=True)
            except (binascii.Error, ValueError):
                return None
            return data if len(data) == ENVELOPE else None
    return None


def opened(key: str, value: str) -> str | None:
    """The secret of the setting KEY. None: not encrypted for this device, damaged, or of another setting."""
    number = modulus()
    data = _envelope(value, key_id(number)) if number else None
    if data is None:
        return None
    said = shell.run(
        "openssl",
        "pkeyutl",
        "-decrypt",
        "-inkey",
        secret.SETTINGS_KEY.path(),
        *OAEP,
        stdin=data.decode(files.ENCODING, files.ERRORS),
    )
    name, newline, plain = said.stdout.partition("\n")
    if said.returncode or not newline or name != key:
        return None
    return plain
