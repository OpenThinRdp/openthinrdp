"""Who the secret typed or shown at the device is of, and the credential it opens."""

import os
from pathlib import Path

from .. import conf, files
from ..refused import Refused
from . import PIN, USER, attempts, authorization, event, fingerprint, lockout, named_by_user, names, people, tpm


def whose(named: str, settings: conf.Layers) -> str:
    """The user the desktop is for, whom the secret has to be of; "" when it says so itself, as a badge does."""
    if not tpm.there() or not fingerprint.there() or not people.enrolled():
        raise Refused(7, "")
    if named and not USER.fullmatch(named):
        raise Refused(2, "")
    if settings.get("SIGNIN_DESKTOP") == "personal":
        return named
    # a station: always its own user, whatever the kiosk asks
    if not (station := settings.get("DEFAULT_USER")):
        raise Refused(7, "")
    return station


def _nobody(user: str, tried: attempts.Attempts) -> Refused:
    seconds = tried.add(user)
    event(f"wrong secret for {user or 'a badge'} ({tried.wrong} wrong in a row)")
    if tried.blocked:
        event(f"{tried.wrong} wrong in a row, this device takes no more until the manager unblocks it")
        return Refused(5, "")
    return Refused(3, str(seconds))


def _tries() -> attempts.Attempts:
    """The wrong ones before this secret, which may be tried."""
    tried = attempts.Attempts.read()
    if tried.blocked:
        raise Refused(5, "")
    if tried.wait:
        raise Refused(4, str(tried.wait))
    try:
        tried.keep()  # what cannot be counted is not tried: it would cost nothing
    except OSError as why:
        event(f"the wrong ones cannot be counted ({why})")
        raise Refused(6, "") from why
    if seconds := lockout.wait():
        event("the TPM counted too many wrong ones: one more in a while, or when the manager unblocks the device")
        raise Refused(4, str(seconds))
    return tried


def _person(user: str, secret: str, primary: Path, work: Path, *, by_name: bool) -> people.Person | None:
    if by_name:
        return people.find("", user) if PIN.fullmatch(secret) else None
    name = names(secret)
    return people.find(fingerprint.of(name, primary, work), user) if name else None


def _opened(person: people.Person, secret: str, primary: Path, work: Path) -> bytes | None:
    """None: the secret is not theirs."""
    file = work / "authorization"
    files.write(file, authorization(secret), 0o600)
    try:
        return tpm.unseal(primary, person.folder / "opens", file, work)
    except tpm.Failed as why:
        if tpm.WRONG in why.args[0].lower():
            return None
        raise


def find(named: str, secret: str, work: Path) -> bytes:
    """ "KIND ID USER", a line, and the credential: the PIN of the key, or the password. Under LOCK: tries at the same
    moment would each count one more from the same number, and the limits never be reached."""
    if os.geteuid():
        raise Refused(2, "")
    settings = conf.Layers()
    user = whose(named, settings)
    try:
        tried = _tries()
        primary = tpm.primary(work)
        person = _person(user, secret, primary, work, by_name=named_by_user(settings))
        opened = _opened(person, secret, primary, work) if person else None
    except fingerprint.Lost as why:
        event("the TPM was cleared, or is another one: nobody can sign in until the manager enrols everybody again")
        raise Refused(6, "") from why
    except tpm.Failed as why:
        event(f"the TPM did not answer ({why})")
        raise Refused(6, "") from why
    if not person or opened is None:
        raise _nobody(person.user if person else user, tried)
    enrolled = [each.user for each in people.enrolled()]
    tried.got_in(person.user, enrolled, pin_alone=settings.get("SIGNIN") == "pin")
    event(f"{person.id} for {person.user}")
    return files.to_bytes(f"{person.kind} {person.id} {person.user}\n") + opened + b"\n"
