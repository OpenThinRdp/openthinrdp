"""The limit of the TPM itself on wrong secrets, above the one of the device. Its counter is cleared with a password of
the manager only."""

from pathlib import Path

from .. import files
from ..refused import Refused
from . import FOLDER, attempts, event, people, tpm

OURS = FOLDER / "lockout"  # the password is the manager's
SHORTEST = 16  # a password; anything shorter is not tried: a wrong one closes the lockout for a day
MOST, ONE_MORE, CLOSED = 32, 7200, 86400  # wrong ones in a row; seconds until one more; seconds after a wrong password


def state(passwords: set[str]) -> str:
    if "lockout" not in passwords:
        return "open"
    return "ours" if OURS.exists() else "foreign"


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
    limits = ("-n", str(MOST), "-t", str(ONE_MORE), "-l", str(CLOSED))
    tpm.run("tpm2_dictionarylockout", "-Q", "-s", *limits)
    tpm.run("tpm2_changeauth", "-Q", "-c", "l", f"file:{file}")
    people.readable(FOLDER)
    OURS.touch()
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
