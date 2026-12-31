"""What the manager does with a secret, done with OpenSSL: the tests of sealed.py."""

import base64
import subprocess
from pathlib import Path

from otr import sealed


def made(directory: Path, name: str) -> tuple[Path, str]:
    """A key pair of 3072 bits as another device makes it: the file of its private key, its SECRETS_KEY."""
    key = directory / f"{name}.pem"
    bits = f"rsa_keygen_bits:{sealed.BITS}"
    words = ["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", bits, "-out", str(key)]
    subprocess.run(words, check=True, capture_output=True)
    said = subprocess.run(
        ["openssl", "rsa", "-in", str(key), "-noout", "-modulus"], check=True, capture_output=True, text=True
    )
    number = bytes.fromhex(said.stdout.strip().partition("=")[2])
    return key, base64.b64encode(number).decode()


def envelope(directory: Path, public_key: str, plain: str) -> str:
    """<id>.<envelope> of PLAIN for the key of which PUBLIC_KEY is the SECRETS_KEY."""
    number = base64.b64decode(public_key)
    # the public key of a modulus, as the manager builds it: the exponent is 65537
    text = f"asn1=SEQUENCE:key\n[key]\nn=INTEGER:0x{number.hex()}\ne=INTEGER:65537\n"
    (directory / "public.cnf").write_text(text)
    der = directory / "public.der"
    subprocess.run(
        ["openssl", "asn1parse", "-genconf", str(directory / "public.cnf"), "-out", str(der), "-noout"],
        check=True,
        capture_output=True,
    )
    words = ["openssl", "pkeyutl", "-encrypt", "-pubin", "-keyform", "DER", "-inkey", str(der), *sealed.OAEP]
    said = subprocess.run(words, input=plain.encode(), check=True, capture_output=True)
    return f"{sealed.key_id(number)}.{base64.b64encode(said.stdout).decode()}"


def value(directory: Path, key: str, plain: str, *public_keys: str) -> str:
    """The value of a .conf as the manager writes it."""
    return sealed.PREFIX + ",".join(envelope(directory, public, f"{key}\n{plain}") for public in public_keys)
