"""The limit of the TPM itself on wrong secrets, the one a stolen device keeps. Its counter is cleared with a password
of the manager only.

A TPM that reached it opens nothing, not even what the device keeps for itself (otr/secret.py: the password of the
folder, the key of the Wi-Fi). So the device stops a few before."""

from pathlib import Path

from .. import files
from ..refused import Refused
from . import FOLDER, attempts, event, people, tpm

OURS = FOLDER / "lockout"  # the password is the manager's
SHORTEST = 16  # a password; anything shorter is not tried: a wrong one closes the lockout for a day
MOST, ONE_MORE = 32, 3600  # wrong ones; seconds until one is forgotten
AFTER_WRONG_PASSWORD = 86400  # seconds the lockout takes no password
KEPT = 4  # wrong ones never tried, with the limits set here (protect)


def state(passwords: set[str]) -> str:
    if "lockout" not in passwords:
        return "open"
    return "ours" if OURS.exists() else "foreign"


def wait() -> int:
    """Seconds until another secret may be tried; 0: now."""
    wrong, most, one_more = tpm.wrong_ones()
    # a third of the tries at most: a TPM as it comes allows three, and KEPT of them would refuse even the right one
    return one_more if wrong >= most - min(KEPT, most // 3) else 0


def closed() -> bool:
    try:
        return tpm.there() and wait() > 0
    except tpm.Failed:  # it did not answer now: the status says lockout=unknown, and nobody signs in (find.py)
        return False


def _mark() -> None:
    """Before the TPM has the password, and on the disk: with the power gone in between it is still known as ours.
    A mark without a password says nothing (state)."""
    people.readable(FOLDER)
    files.write(OURS, "")
    files.sync(FOLDER, FOLDER.parent)


def protect(password: str, work: Path) -> None:
    """The password given, while there is none."""
    if not tpm.there():
        raise Refused(7, "no TPM 2.0 on this device")
    if len(files.to_bytes(password)) < SHORTEST:
        raise Refused(2, f"a password of {SHORTEST} characters at least")
    match state(tpm.passwords()):
        case "ours":
            raise Refused(0, "the lockout of the TPM already has the password of the manager")
        case "foreign":
            raise Refused(
                7, "the lockout of the TPM has a password set by another system: clear the TPM in the firmware setup"
            )
    file = work / "password"
    files.write(file, password, 0o600)
    limits = ("-n", str(MOST), "-t", str(ONE_MORE), "-l", str(AFTER_WRONG_PASSWORD))
    tpm.run("tpm2_dictionarylockout", "-Q", "-s", *limits)
    _mark()
    tpm.run("tpm2_changeauth", "-Q", "-c", "l", f"file:{file}")
    event("the lockout of the TPM has the password of the manager")


def unlock(password: str, work: Path) -> None:
    """The count of the device back to zero, and the one of the TPM when the manager has its password."""
    attempts.forget()
    event("unblocked by the manager")
    if len(files.to_bytes(password)) < SHORTEST or not tpm.there() or state(tpm.passwords()) != "ours":
        return
    file = work / "password"
    files.write(file, password, 0o600)
    tpm.run("tpm2_dictionarylockout", "-Q", "-c", "-p", f"file:{file}")
    event("the counter of the TPM back to zero")
