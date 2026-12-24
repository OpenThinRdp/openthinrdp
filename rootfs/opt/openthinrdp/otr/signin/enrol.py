"""Enrolling a person, by the manager: with a password in one step; with a certificate in two, the request made here and
then the certificate its authority issued."""

import base64
import contextlib
import hashlib
import os
import pwd
import shutil
from dataclasses import dataclass
from pathlib import Path

from .. import files, paths, shell, signed
from ..refused import Refused
from . import FOLDER, SECRET, USER, authorization, event, fingerprint, people, tpm

MOST = 1 << 16  # bytes of a certificate
AGAIN = (
    "the fingerprint key of this device answers no more on this start (PCR 7 changed: Secure Boot or its keys): "
    "forget all, then enrol everybody again"
)


@dataclass(frozen=True)
class Newcomer:
    id: str
    kind: str
    user: str


def may(who: Newcomer) -> None:
    if not (people.ID.fullmatch(who.id) and USER.fullmatch(who.user) and who.kind in ("cert", "password")):
        raise Refused(2, "usage: enroll ID cert|password USER")
    if not tpm.there():
        raise Refused(7, "no TPM 2.0 on this device: no sign-in with a PIN or a badge")
    if "endorsement" in tpm.passwords():
        raise Refused(
            7,
            "the endorsement hierarchy of the TPM has a password set by another system: "
            "clear the TPM in the firmware setup",
        )


def _tag(secret: str, primary: Path, work: Path) -> str:
    people.readable(FOLDER)
    if not fingerprint.there():
        fingerprint.make(primary, work)
    try:
        return fingerprint.of(secret, primary, work)
    except fingerprint.Changed as why:
        raise Refused(6, AGAIN) from why


def enrol(who: Newcomer, secret: str, password: str, work: Path) -> str:
    """Returns the certificate request of a "cert". PASSWORD: of Windows, for the other kind."""
    if not SECRET.fullmatch(secret):
        raise Refused(
            2,
            "the secret is a PIN of 4 to 12 digits, a badge of 4 to 64 digits and lower case letters, "
            "or a badge, a + and a PIN",
        )
    primary = tpm.primary(work)
    tag = _tag(secret, primary, work)
    if people.taken(tag, who.id):
        raise Refused(8, "another person of this device has the same secret")
    allowed = work / "authorization"
    files.write(allowed, authorization(secret), 0o600)
    request = ""
    with people.new(who.id, who.user, tag) as folder:
        if who.kind == "cert":
            request = _key(who.id, folder, allowed, work / "request")
        else:
            _password(password, folder, allowed, primary, work / "password")
    if request:
        event(f"key made in the TPM for {who.id} ({who.user}), certificate request ready")
    else:
        people.done(who.id)
        event(f"{who.id} enrolled for {who.user} (password sealed in the TPM)")
    return request


def _password(password: str, folder: Path, allowed: Path, primary: Path, typed: Path) -> None:
    if not password:
        raise Refused(2, "no password")
    files.write(typed, password, 0o600)
    tpm.seal(primary, typed, allowed, folder / "pw")
    for file in folder.iterdir():
        file.chmod(0o600)


def _key(ident: str, folder: Path, allowed: Path, request: Path) -> str:
    """The name in the request does not matter: the authority takes the one of the user from the directory."""
    key = folder / "key.tss"
    tpm.run(paths.HOME / "run", "signin.tpm_key", key, typed=files.value(allowed))
    providers = ("-provider", "tpm2", "-provider", "default")
    subject = ("-subj", f"/CN={ident}", "-out", request)
    tpm.run("openssl", "req", *providers, "-new", "-key", key, "-passin", f"file:{allowed}", *subject)
    files.write(folder / "req.pub", f"{public_key('req', request)}\n", 0o600)
    # the FreeRDP of the kiosk reads it, no other account does
    os.chown(key, -1, pwd.getpwnam(paths.KIOSK_USER).pw_gid)
    key.chmod(0o640)
    return request.read_text(encoding="ascii")


def public_key(kind: str, file: Path) -> str:
    """The hash of the one in a request ("req") or a certificate ("x509"); "" when FILE is neither."""
    found = signed.PEM.search(shell.output("openssl", kind, "-in", file, "-noout", "-pubkey"))
    return hashlib.sha256(base64.b64decode(found[1])).hexdigest() if found else ""


def _named(ident: str) -> None:
    if not people.ID.fullmatch(ident):
        raise Refused(2, "not the id of a person")


def install(ident: str, certificate: bytes, work: Path) -> None:
    _named(ident)
    folder = people.waiting(ident)
    if not (asked := files.value(folder / "req.pub")):
        raise Refused(5, f"no request pending for {ident}")
    file = work / "certificate"
    files.write(file, certificate)
    if public_key("x509", file) != asked:
        raise Refused(2, "the certificate is not the one of the request")
    # the kiosk reads it, and the key as the TPM wraps it: of use only in this TPM, with the secret
    files.write(folder / "cert.pem", certificate, 0o644)
    (folder / "req.pub").unlink()
    people.done(ident)
    ends = shell.output("openssl", "x509", "-in", file, "-noout", "-enddate").strip().removeprefix("notAfter=")
    event(f"certificate of {ident} installed (valid until {ends})")


def forget_all() -> None:
    if people.PEOPLE.is_dir() or fingerprint.there():
        with contextlib.suppress(FileNotFoundError):  # anything else: not said as removed
            shutil.rmtree(people.PEOPLE)
        fingerprint.forget()
        event("every person and the fingerprint key removed from this device")


def forget(ident: str) -> None:
    _named(ident)
    if people.forget(ident):
        event(f"{ident} removed from this device")
