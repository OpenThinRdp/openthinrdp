"""Who the secret typed or shown at the device is of, and the credential it opens."""

import os
from pathlib import Path

from .. import conf, files
from ..refused import Refused
from . import SECRET, USER, attempts, authorization, event, fingerprint, people, tpm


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


def _tag(secret: str, primary: Path, work: Path) -> str:
    try:
        return fingerprint.of(secret, primary, work)
    except fingerprint.Changed as why:
        event(
            "the fingerprint key answers no more on this start (PCR 7 changed: Secure Boot or its keys); "
            "the manager enrols everybody again"
        )
        raise Refused(6, "") from why
    except tpm.Failed as why:
        event(f"the TPM made no fingerprint ({why})")
        raise Refused(6, "") from why


def _nobody(user: str, tried: attempts.Attempts) -> Refused:
    seconds = tried.add(user)
    event(f"secret of nobody for {user or 'a badge'} ({tried.wrong} wrong in a row)")
    if tried.blocked:
        event(f"{tried.wrong} wrong in a row, this device takes no more until the manager unblocks it")
        return Refused(5, "")
    return Refused(3, str(seconds))


def _opened(person: people.Person, primary: Path, allowed: str, work: Path) -> bytes:
    if person.kind == "cert":
        return files.to_bytes(allowed)
    file = work / "authorization"
    files.write(file, allowed, 0o600)
    try:
        return tpm.unseal(primary, person.folder / "pw", file, work)
    except tpm.Failed as why:
        event(f"the TPM did not open the password of {person.id} ({why})")
        raise Refused(6, "") from why


def find(named: str, secret: str, work: Path) -> bytes:
    """ "KIND ID USER", a line, and the credential: the PIN of the key, or the password. Under LOCK: tries at the same
    moment would each count one more from the same number, and the limits never be reached."""
    if os.geteuid():
        raise Refused(2, "")
    settings = conf.Layers()
    user = whose(named, settings)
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
    try:
        primary = tpm.primary(work)
    except tpm.Failed as why:
        event(f"the TPM did not answer ({why})")
        raise Refused(6, "") from why
    person = people.find(_tag(secret, primary, work), user) if SECRET.fullmatch(secret) else None
    if not person:
        raise _nobody(user, tried)
    credential = _opened(person, primary, authorization(secret), work)
    enrolled = [each.user for each in people.enrolled()]
    tried.got_in(person.user, enrolled, pin_alone=settings.get("SIGNIN") == "pin")
    event(f"{person.id} for {person.user}")
    return files.to_bytes(f"{person.kind} {person.id} {person.user}\n") + credential + b"\n"
