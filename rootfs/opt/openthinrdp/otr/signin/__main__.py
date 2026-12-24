"""The commands of signing in with a PIN or a badge, as root: the manager's over SSH (signin-key.sh), find of the kiosk.
Every secret and password comes on the input, a line each: every account reads the arguments of a program.

    status                 tpm=yes|no|foreign, lockout=ours|open|foreign, fp=none|ok|lost|unknown (fingerprint.py),
                           fails=N, wait=SECONDS, blocked=yes|no, then person=ID KIND USER ENROLLED-AT for each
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

import os
import signal
import sys
import tempfile
from pathlib import Path

from .. import files, paths
from ..refused import Refused
from . import LOCK, LOCK_WAIT, attempts, enrol, find, fingerprint, lockout, people, tpm

USAGE = "status | enroll ID cert|password USER | install ID | forget ID|all | lockout | unlock | find [USER]"


def line() -> str:
    return sys.stdin.buffer.readline().decode(files.ENCODING, files.ERRORS).rstrip("\r\n")


def status(work: Path) -> None:
    passwords = tpm.passwords()
    there = "foreign" if "endorsement" in passwords else "yes"
    tried = attempts.Attempts.read()
    print(f"tpm={there if tpm.there() else 'no'}")
    print(f"lockout={lockout.state(passwords)}")
    print(f"fp={fingerprint.state(work)}")
    print(f"fails={tried.wrong}\nwait={tried.wait}\nblocked={'yes' if tried.blocked or lockout.closed() else 'no'}")
    for person in people.enrolled():
        print(f"person={person.id} {person.kind} {person.user} {person.since}")


def alone(arguments: list[str], work: Path) -> None:
    """What changes the count of the wrong ones: one at a time."""
    typed = line()
    with files.locked(LOCK, LOCK_WAIT) as mine:
        if not mine:
            raise Refused(6, "another secret is being looked at")
        if arguments == ["unlock"]:
            lockout.unlock(typed, work)
        else:
            sys.stdout.buffer.write(find.find("".join(arguments[1:]), typed, work))


def command(arguments: list[str], work: Path) -> None:
    match arguments:
        case ["status"]:
            status(work)
        case ["enroll", *asked] if len(asked) == 3:
            who = enrol.Newcomer(*asked)
            enrol.may(who)
            secret, password = line(), line() if who.kind == "password" else ""
            print(enrol.enrol(who, secret, password, work), end="")
        case ["install", ident]:
            enrol.install(ident, sys.stdin.buffer.read(enrol.MOST), work)
        case ["forget", "all"]:
            enrol.forget_all()
        case ["forget", ident]:
            enrol.forget(ident)
        case ["lockout"]:
            lockout.protect(line(), work)
        case ["unlock"] | ["find"] | ["find", _]:
            alone(arguments, work)
        case _:
            raise Refused(2, f"usage: signin-key.sh {USAGE}")


def main(arguments: list[str]) -> int:
    # root's alone, all that is written: the kiosk account is in the group tss, and with the fingerprint key it could
    # try every badge
    os.umask(0o077)
    try:
        with tempfile.TemporaryDirectory(prefix="signin.", dir=paths.RUN) as work:  # in memory
            command(arguments, Path(work))
    except tpm.Failed as why:
        print(*why.args, file=sys.stderr)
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
