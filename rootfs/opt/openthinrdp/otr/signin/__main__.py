"""The commands of signing in with a PIN or a badge, as root: the manager's over SSH (signin-key.sh), find of the kiosk.
Every secret and password comes on the input, a line each: every account reads the arguments of a program.

    status                 tpm=yes|no|foreign, lockout=ours|open|foreign,
                           license=yes|expiring|expired|removed|no (licensing.py),
                           fp=none|ok|lost|unknown (fingerprint.py), fails=N, wait=SECONDS, blocked=yes|no,
                           then person=ID KIND USER ENROLLED-AT for each.
                           fails: the wrong ones that count towards the block (attempts.py). lockout=unknown: the TPM
                           did not answer
    enroll ID KIND USER    the secret; for KIND password a second line, the Windows password. cert: the certificate
                           request (PEM) on the output
    install ID             the certificate (PEM) issued for that request
    forget ID|all          the credentials of a person; all: of everybody, and the fingerprint key with them
    lockout                a password for the lockout of the TPM, given while it has none
    unlock                 the wrong ones forgotten; with the password of the lockout those of the TPM too, with an
                           empty line not. 6: the TPM refused it, those of the device are forgotten all the same
    find [USER]            the secret. 0: "KIND ID USER", then the credential

Exit codes: 2 a wrong request, 3 a secret of nobody and 4 wait (the seconds to wait on the output), 5 blocked, or no
request pending, 6 the TPM failed, 7 not on this device, 8 the PIN or the badge of somebody else."""

import contextlib
import functools
import os
import signal
import sys
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

from .. import files, licensing, paths
from ..refused import Refused
from . import LINE, LOCK, LOCK_WAIT, attempts, enrol, find, fingerprint, lockout, people, tpm

USAGE = "status | enroll ID cert|password USER | install ID | forget ID|all | lockout | unlock | find [USER]"


def line() -> str:
    return sys.stdin.buffer.readline(LINE).decode(files.ENCODING, files.ERRORS).rstrip("\r\n")


def _of_the_tpm() -> tuple[str, str]:
    """What status says of the TPM and of its lockout. One that did not answer is not one without a password."""
    there = "yes" if tpm.there() else "no"
    try:
        passwords = tpm.passwords()
    except tpm.Failed:
        return there, "unknown"
    if there == "yes" and "endorsement" in passwords:
        there = "foreign"
    return there, lockout.state(passwords)


def status(work: Path) -> None:
    there, locked = _of_the_tpm()
    tried = attempts.Attempts.read()
    print(f"tpm={there}")
    print(f"lockout={locked}")
    print(f"license={licensing.state()}")
    print(f"fp={fingerprint.state(work)}")
    print(f"fails={tried.total}\nwait={tried.wait}\nblocked={'yes' if tried.blocked or lockout.closed() else 'no'}")
    for person in people.enrolled():
        print(f"person={person.id} {person.kind} {person.user} {person.since}")


@contextlib.contextmanager
def alone() -> Iterator[None]:
    """What changes the people, the count of the wrong ones or the TPM: one at a time."""
    with files.locked(LOCK, LOCK_WAIT) as mine:
        if not mine:
            raise Refused(6, "another request of the sign-in is under way")
        yield


def _enroll(who: enrol.Newcomer, secret: str, password: str, work: Path) -> None:
    print(enrol.enrol(who, secret, password, work), end="")


def _find(user: str, secret: str, work: Path) -> None:
    sys.stdout.buffer.write(find.find(user, secret, work))


def asked(arguments: list[str], work: Path) -> Callable[[], object]:
    """The command, with its input read: nobody waits for the lock while it comes."""
    match arguments:
        case ["enroll", *given] if len(given) == 3:
            who = enrol.Newcomer(*given)
            enrol.may(who)
            secret, password = line(), line() if who.kind == "password" else ""
            return functools.partial(_enroll, who, secret, password, work)
        case ["install", ident]:
            return functools.partial(enrol.install, ident, sys.stdin.buffer.read(enrol.MOST), work)
        case ["forget", "all"]:
            return enrol.forget_all
        case ["forget", ident]:
            return functools.partial(enrol.forget, ident)
        case ["lockout"]:
            return functools.partial(lockout.protect, line(), work)
        case ["unlock"]:
            return functools.partial(lockout.unlock, line(), work)
        case ["find", *named] if len(named) <= 1:
            return functools.partial(_find, named[0] if named else "", line(), work)
    raise Refused(2, f"usage: signin-key.sh {USAGE}")


def command(arguments: list[str], work: Path) -> None:
    if arguments == ["status"]:
        status(work)
        return
    act = asked(arguments, work)
    with alone():
        act()


def main(arguments: list[str]) -> int:
    # root's alone, all that is written: the kiosk account may reach the TPM, and with the fingerprint key it could
    # try every badge
    os.umask(0o077)
    try:
        with tempfile.TemporaryDirectory(prefix="signin.", dir=paths.RUN) as work:  # in memory
            command(arguments, Path(work))
    except tpm.Failed as why:
        print(*why.args, file=sys.stderr)
        return 6
    except OSError as why:  # a file of the sign-in there and not read, or not written: nobody is let in, nothing made
        print(f"the sign-in of this device cannot be read or written now: {why}", file=sys.stderr)
        return 6
    except Refused as why:
        # the seconds are for the kiosk
        print(why, file=sys.stdout if why.code in (3, 4) else sys.stderr)
        return why.code
    return 0


if __name__ == "__main__":
    # ended by otrd when it takes too long: as an error, so that the secret in memory goes too
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    sys.exit(main(sys.argv[1:]))
