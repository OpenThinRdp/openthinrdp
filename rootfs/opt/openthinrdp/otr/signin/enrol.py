"""Enrolling a person, by the manager: with a password in one step; with a certificate in two, the request made here and
then the certificate its authority issued."""

import base64
import contextlib
import hashlib
import os
import pwd
import secrets
import shutil
from dataclasses import dataclass
from pathlib import Path

from .. import conf, files, paths, shell, signed
from ..refused import Refused
from . import FOLDER, PIN, USER, authorization, event, fingerprint, named_by_user, names, people, tpm

MOST = 1 << 16  # bytes of a certificate
AGAIN = "the TPM of this device was cleared, or is another one: forget all, then enrol everybody again"
NO_SECRET = (
    "the secret is the PIN of a user (4 to 12 digits), the PIN of a station (6 to 12 digits), a badge alone (6 to 64 "
    "digits and lower case letters), or a badge (from 4), a + and a PIN"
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
    passwords = tpm.passwords()
    # without one, the counter of the wrong ones of a stolen device is cleared by whoever is root on it
    if who.kind == "cert" and "lockout" not in passwords:
        raise Refused(7, "the lockout of the TPM has no password yet: the manager sets it before enrolling")
    if "endorsement" in passwords:
        raise Refused(
            7,
            "the endorsement hierarchy of the TPM has a password set by another system: "
            "clear the TPM in the firmware setup",
        )


def _name(secret: str) -> str:
    """What the fingerprint is made of; "" when the user typed says whose the secret is."""
    by_name = named_by_user(conf.Layers())
    name = "" if by_name else names(secret)
    if not (name or (by_name and PIN.fullmatch(secret))):
        raise Refused(2, NO_SECRET)
    return name


def _tag(name: str, primary: Path, work: Path) -> str:
    """The key is made for a person without a fingerprint too: it tells that the TPM is still the one of everybody."""
    people.readable(FOLDER)
    if not fingerprint.there():
        fingerprint.make(primary, work)
    try:
        tag = fingerprint.of(name, primary, work)
    except fingerprint.Lost as why:
        raise Refused(6, AGAIN) from why
    return tag if name else ""


def enrol(who: Newcomer, secret: str, password: str, work: Path) -> str:
    """Returns the certificate request of a "cert". PASSWORD: of Windows, for the other kind."""
    name = _name(secret)
    if who.kind == "password" and not password:
        raise Refused(2, "no password")
    primary = tpm.primary(work)
    tag = _tag(name, primary, work)
    if people.taken(tag, who.id):
        raise Refused(8, "another person of this device has the same PIN or badge")
    allowed, opens = work / "authorization", work / "opens"
    files.write(allowed, authorization(secret), 0o600)
    # the PIN of a key is one the TPM alone knows: never made of the secret, as Windows gets it
    files.write(opens, secrets.token_hex(16) if who.kind == "cert" else password, 0o600)
    request = ""
    with people.new(who.id, who.user, tag) as folder:
        tpm.seal(primary, opens, allowed, folder / "opens")
        for file in folder.iterdir():
            file.chmod(0o600)
        if who.kind == "cert":
            request = _key(who.id, folder, opens, work / "request")
    if request:
        event(f"key made in the TPM for {who.id} ({who.user}), certificate request ready")
    else:
        people.done(who.id)
        tpm.for_the_kiosk(people.with_key())  # it may have had a certificate
        event(f"{who.id} enrolled for {who.user} (password sealed in the TPM)")
    return request


def _key(ident: str, folder: Path, its_pin: Path, request: Path) -> str:
    """The name in the request does not matter: the authority takes the one of the user from the directory."""
    key = folder / "key.tss"
    tpm.run(paths.HOME / "run", "signin.tpm_key", key, typed=files.value(its_pin))
    providers = ("-provider", "tpm2", "-provider", "default")
    subject = ("-subj", f"/CN={ident}", "-out", request)
    tpm.run("openssl", "req", *providers, "-new", "-key", key, "-passin", f"file:{its_pin}", *subject)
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
    tpm.for_the_kiosk(True)
    ends = shell.output("openssl", "x509", "-in", file, "-noout", "-enddate").strip().removeprefix("notAfter=")
    event(f"certificate of {ident} installed (valid until {ends})")


def forget_all() -> None:
    if people.PEOPLE.is_dir() or fingerprint.there():
        with contextlib.suppress(FileNotFoundError):  # anything else: not said as removed
            shutil.rmtree(people.PEOPLE)
        fingerprint.forget()
        tpm.for_the_kiosk(False)
        event("every person and the fingerprint key removed from this device")


def forget(ident: str) -> None:
    _named(ident)
    if people.forget(ident):
        tpm.for_the_kiosk(people.with_key())
        event(f"{ident} removed from this device")
