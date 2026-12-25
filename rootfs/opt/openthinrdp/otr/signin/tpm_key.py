"""run signin.tpm_key FILE: a new RSA key made by the TPM, written as the TPM wraps it (TSS2 PRIVATE KEY): of use only
in this TPM, and only with its authorization, which comes on the input.

A program of its own because OpenSSL reads its configuration (lib/openssl-tpm2.cnf, the TPM provider) once per process,
and because "openssl genpkey" takes the authorization only as an argument. The parent of the key is the endorsement
hierarchy, which has no password: the owner hierarchy often has one, set by the system the device came with."""

import ctypes
import os
import re
import sys
from pathlib import Path

from . import LINE

ENDORSEMENT = b"0x4000000B"
POINTER, TEXT, NUMBER = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
SAID = ctypes.CFUNCTYPE(NUMBER, TEXT, ctypes.c_size_t, POINTER)
FUNCTIONS = {  # of OpenSSL: what each returns, what it takes
    "OSSL_PROVIDER_load": (POINTER, POINTER, TEXT),
    "EVP_PKEY_CTX_new_from_name": (POINTER, POINTER, TEXT, TEXT),
    "EVP_PKEY_keygen_init": (NUMBER, POINTER),
    "EVP_PKEY_CTX_ctrl_str": (NUMBER, POINTER, TEXT, TEXT),
    "EVP_PKEY_generate": (NUMBER, POINTER, ctypes.POINTER(POINTER)),
    "EVP_PKEY_CTX_free": (None, POINTER),
    "EVP_PKEY_free": (None, POINTER),
    "BIO_new_file": (POINTER, TEXT, TEXT),
    "PEM_write_bio_PrivateKey": (NUMBER, POINTER, POINTER, POINTER, POINTER, NUMBER, POINTER, POINTER),
    "BIO_free_all": (None, POINTER),
    "ERR_print_errors_cb": (None, SAID, POINTER),
}


class Failed(Exception):
    pass


def openssl() -> ctypes.CDLL:
    library = ctypes.CDLL("libcrypto.so.3")
    for name, (returned, *taken) in FUNCTIONS.items():
        function = getattr(library, name)
        function.restype, function.argtypes = returned, taken
    for provider in ("tpm2", "default"):
        if not library.OSSL_PROVIDER_load(None, provider.encode()):
            raise Failed(f"the OpenSSL provider {provider} is missing")
    return library


def errors(library: ctypes.CDLL) -> str:
    """What OpenSSL says went wrong: the TPM busy, a parent it does not take."""
    said: list[str] = []

    def add(text: bytes, _size: int, _more: object) -> int:
        said.append(text.decode(errors="replace").strip())
        return 1

    library.ERR_print_errors_cb(SAID(add), None)
    return " ".join(said)


def generate(library: ctypes.CDLL, authorization: bytes, file: Path) -> bool:
    context = library.EVP_PKEY_CTX_new_from_name(None, b"RSA", b"provider=tpm2")
    key, out = POINTER(), None
    options = {b"bits": b"2048", b"parent": ENDORSEMENT, b"user-auth": authorization}
    try:
        if not (
            context
            and library.EVP_PKEY_keygen_init(context) > 0
            and all(library.EVP_PKEY_CTX_ctrl_str(context, *option) > 0 for option in options.items())
            and library.EVP_PKEY_generate(context, ctypes.byref(key)) > 0
        ):
            return False
        out = library.BIO_new_file(os.fsencode(file), b"w")
        return bool(out) and library.PEM_write_bio_PrivateKey(out, key, None, None, 0, None, None) > 0
    finally:
        library.BIO_free_all(out)
        library.EVP_PKEY_free(key)
        library.EVP_PKEY_CTX_free(context)


def make(file: Path, authorization: bytes) -> None:
    """Failed says why there is no key; then there is no file either."""
    if not re.fullmatch(rb"[0-9a-f]{32}", authorization):
        raise Failed("the authorization must be 32 hexadecimal characters")
    try:
        file.touch(0o600)  # first: a file that cannot be written is no failure of the TPM
    except OSError as why:
        raise Failed(f"cannot write {file}: {why.strerror}") from why
    try:
        library = openssl()
        if not generate(library, authorization, file):
            raise Failed(f"the TPM did not make the key: {errors(library)}")
    except (Failed, OSError):
        file.unlink()
        raise


def main(arguments: list[str]) -> int:
    if len(arguments) != 1:
        print("usage: run signin.tpm_key FILE (the authorization on the input)", file=sys.stderr)
        return 2
    os.umask(0o077)
    try:
        make(Path(arguments[0]), sys.stdin.buffer.readline(LINE).strip())
    except (Failed, OSError) as why:
        print(why, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
