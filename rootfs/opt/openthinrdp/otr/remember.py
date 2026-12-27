"""run remember store USER | get | mac HOST MAC | forget: what is kept to sign in by itself, as root (otrd for the
kiosk).

The password of the default user (REMEMBER_PASSWORD=on: power on, and the desktop opens), a secret like the others
(secret.py). store takes it on standard input; get prints "user<TAB>password" for the default user of now, else exits 1;
forget when the setting goes off or Windows refused it. mac: the address of a computer learnt after a connection, for
Wake-on-LAN."""

import re
import sys
from pathlib import Path

from . import conf, events, files, paths
from .secret import Secret
from .settings import values

LOGIN = Secret("rdp-login")
LONGEST = 1024  # bytes of a password
MOST_COMPUTERS = 256  # the kiosk may ask this: never a disk filled with names


def allowed_user(settings: conf.Layers) -> str:
    """Whose password is kept: the default user, with the setting on."""
    return settings.get("DEFAULT_USER") if settings.get("REMEMBER_PASSWORD") == "on" else ""


def store(user: str, password: str) -> int:
    """Exactly as typed."""
    if not user or user != allowed_user(conf.Layers()) or not password:
        return 1
    text = f"{user}\t{password}"
    if LOGIN.read() == text:
        return 0  # nothing written to the TPM at every sign-in for nothing
    if not LOGIN.keep(text):
        return 1
    events.event(f"password of {user} remembered")
    return 0


def store_typed(user: str) -> int:
    """The password on the standard input; one longer than we keep is not kept cut."""
    typed = sys.stdin.buffer.read(LONGEST + 1)
    if len(typed) > LONGEST:
        events.event(f"password of {user} not remembered: longer than {LONGEST} bytes")
        return 1
    return store(user, typed.decode(files.ENCODING, files.ERRORS))


def get() -> int:
    user = allowed_user(conf.Layers())
    # split at the first tab only: the password may hold tabs
    kept, tab, password = (LOGIN.read() or "").partition("\t") if user else ("", "", "")
    if not tab or not password or kept != user:
        return 1
    sys.stdout.buffer.write(files.to_bytes(f"{kept}\t{password}\n"))
    return 0


def wake_file(host: str) -> Path | None:
    """Where the MAC address learnt for HOST is; None: no name of a computer."""
    return paths.STATE / "wake" / host if re.fullmatch(values.HOST, host) else None


def learn(host: str, mac: str) -> int:
    mac = mac.lower()
    if not (known := wake_file(host)) or not re.fullmatch(values.MAC, mac):
        return 1
    folder = known.parent
    if files.read(known) == f"{mac}\n":
        return 0
    if not known.is_file() and folder.is_dir() and len(list(folder.iterdir())) >= MOST_COMPUTERS:
        return 1
    folder.mkdir(parents=True, exist_ok=True)
    files.write(known, f"{mac}\n")
    events.event(f"Wake-on-LAN: MAC address of {host} learnt ({mac})")
    return 0


def main(arguments: list[str]) -> int:
    match arguments:
        case ["store", user]:
            return store_typed(user)
        case ["get"]:
            return get()
        case ["mac", host, mac]:
            return learn(host, mac)
        case ["forget"]:
            if LOGIN.forget():
                events.event("remembered password forgotten")
        case _:
            print("usage: run remember store USER | get | mac HOST MAC | forget", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
