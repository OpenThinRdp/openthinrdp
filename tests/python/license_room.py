"""For the tests of the licences: a site with the keys a request carries, and the request as its manager writes it.
Everything is made here and thrown away."""

import base64
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from otr import signed

PUBLISH = Path(__file__).parents[2] / "management/publish"
# the DER of a private X25519 key up to its scalar
X25519_PRIVATE_DER = bytes.fromhex("302e020100300506032b656e04220420")


def run(*command: object, **env: str) -> str:
    done = subprocess.run([str(c) for c in command], check=True, capture_output=True, text=True, env=os.environ | env)
    return done.stdout


def licence_keys(folder: Path) -> signed.Key:
    """A licence key of both kinds, laid out as the script wants them."""
    home = folder / "gnupg"
    home.mkdir(mode=0o700, parents=True)
    gpg = ("gpg", "--homedir", home, "-q", "--batch", "--passphrase", "")
    run(*gpg, "--quick-gen-key", "<licences@example.invalid>", "ed25519", "sign", "never")
    key = signed.Key("the licences", folder / "openthinrdp-license.asc", folder / "openthinrdp-license-mldsa.pem")
    run(*gpg, "--armor", "--export", "-o", key.openpgp)
    run("openssl", "genpkey", "-algorithm", "ML-DSA-65", "-out", folder / "license-mldsa.key")
    run("openssl", "pkey", "-in", folder / "license-mldsa.key", "-pubout", "-out", key.mldsa)
    return key


def output(*command: object) -> bytes:
    return subprocess.run([str(c) for c in command], check=True, capture_output=True).stdout


def public_der(private: Path) -> bytes:
    return output("openssl", "pkey", "-in", private, "-pubout", "-outform", "DER")


@dataclass(frozen=True)
class Encryption:
    """The key of encryption of a site: the scalar of X25519 and the private key of ML-KEM-768, in a file."""

    scalar: bytes
    mlkem: Path

    def publics(self) -> dict[str, str]:
        point = X25519PrivateKey.from_private_bytes(self.scalar).public_key()
        x25519 = point.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
        both = {"x25519": x25519, "mlkem768": public_der(self.mlkem)}
        return {name: base64.b64encode(der).decode() for name, der in both.items()}

    def opened(self, wrapped: bytes, module: str, site: str) -> bytes:
        """The key of the module, as the manager opens it (SiteKem.Unwrap)."""
        magic, point, cipher = wrapped[:5], wrapped[5:37], wrapped[37:1125]
        nonce, sealed = wrapped[1125:1137], wrapped[1137:]
        given = self.mlkem.parent / "cipher"
        given.write_bytes(cipher)
        secret = output("openssl", "pkeyutl", "-decap", "-inkey", self.mlkem, "-in", given, "-secret", "/dev/stdout")
        mine = X25519PrivateKey.from_private_bytes(self.scalar)
        secret += mine.exchange(X25519PublicKey.from_public_bytes(point))
        info = b"OTR module key 1\0" + module.encode() + b"\0" + point + cipher
        aes = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(secret)
        return AESGCM(aes).decrypt(nonce, sealed, magic + module.encode() + b"\0" + site.encode())


def encryption(folder: Path) -> Encryption:
    folder.mkdir(parents=True, exist_ok=True)
    x25519, mlkem = folder / "x25519.pem", folder / "mlkem.pem"
    output("openssl", "genpkey", "-algorithm", "X25519", "-out", x25519)
    output("openssl", "genpkey", "-algorithm", "ML-KEM-768", "-out", mlkem)
    der = output("openssl", "pkey", "-in", x25519, "-outform", "DER")
    return Encryption(der.removeprefix(X25519_PRIVATE_DER), mlkem)


class Site:
    """A site: its signing key (the folder of licence_keys, as good as any other) and its key of encryption."""

    def __init__(self, key: signed.Key) -> None:
        self.key = key
        self.home = key.openpgp.parent / "gnupg"
        self.id = key.fingerprints[0]
        self.encryption = encryption(key.openpgp.parent / "encryption")

    def public(self) -> str:
        binary = output("gpg", "--homedir", self.home, "--batch", "--export")
        return base64.b64encode(binary).decode()

    def lines(self, modules: str = "signin", **other: str) -> list[str]:
        """The lines that are signed; OTHER: a value in place of the one of the site."""
        said = {"site": self.id, "modules": modules, "manager": "1.4.0"} | self.encryption.publics()
        said |= {"pubkey": self.public()} | other
        return ["OTR-LICENCE-REQUEST 2", *(f"{name}={value}" for name, value in said.items())]

    def sig(self, lines: list[str]) -> str:
        text = self.home / "request.txt"
        text.write_bytes("".join(f"{line}\n" for line in lines).encode())
        signature = output("gpg", "--homedir", self.home, "--batch", "--detach-sign", "-o", "-", text)
        return "sig=" + base64.b64encode(signature).decode()

    def request(self, modules: str = "signin", **other: str) -> list[str]:
        lines = self.lines(modules, **other)
        return [*lines, self.sig(lines)]


def written(file: Path, lines: list[str], end: str = "\n", before: str = "") -> Path:
    file.write_bytes((before + "".join(line + end for line in lines)).encode())
    return file
