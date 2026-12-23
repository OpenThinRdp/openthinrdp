"""run remember store USER | get | mac HOST MAC | forget: what is kept to sign in by itself, as root (otrd for the kiosk).

The password of the default user (REMEMBER_PASSWORD=on: power on, and the desktop opens), a secret like the others (vault.py).
store takes it on standard input; get prints "user<TAB>password" for the default user of now, else exits 1; forget when the
setting goes off or Windows refused it. mac: the address of a computer learnt after a connection, for Wake-on-LAN.
"""
import re
import sys

from . import conf, events, files, paths
from .vault import Secret

LOGIN = Secret("rdp-login")
LONGEST = 1024              # bytes of a password
MOST_COMPUTERS = 256        # the kiosk may ask this: never a disk filled with names


def allowed_user(settings: conf.Layers) -> str:
    """Whose password is kept: the default user, with the setting on."""
    return settings.get("DEFAULT_USER") if settings.get("REMEMBER_PASSWORD") == "on" else ""


def store(user: str, password: str) -> int:
    """Exactly as typed, newlines too."""
    if not user or user != allowed_user(conf.Layers()) or not password:
        return 1
    text = f"{user}\t{password}"
    if LOGIN.read() == text:
        return 0            # nothing written to the TPM at every sign-in for nothing
    if not LOGIN.keep(text):
        return 1
    events.event(f"password of {user} remembered")
    return 0


def get() -> int:
    user = allowed_user(conf.Layers())
    # split at the first tab only: the password may hold tabs and newlines
    kept, tab, password = (LOGIN.read() or "").partition("\t") if user else ("", "", "")
    if not tab or not password or kept != user:
        return 1
    sys.stdout.buffer.write(files.to_bytes(f"{kept}\t{password}\n"))
    return 0


def learn(host: str, mac: str) -> int:
    mac = mac.lower()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.:-]{0,252}", host) or not re.fullmatch(r"([0-9a-f]{2}:){5}[0-9a-f]{2}", mac):
        return 1
    folder = paths.STATE / "wake"
    known = folder / host
    if files.read(known) == f"{mac}\n":
        return 0
    if not known.is_file() and folder.is_dir() and len(list(folder.iterdir())) >= MOST_COMPUTERS:
        return 1
    folder.mkdir(parents=True, exist_ok=True)
    known.write_text(f"{mac}\n")
    events.event(f"Wake-on-LAN: MAC address of {host} learnt ({mac})")
    return 0


def main(arguments: list[str]) -> int:
    match arguments:
        case ["store", user]:
            return store(user, sys.stdin.buffer.read(LONGEST).decode(files.ENCODING, files.ERRORS))
        case ["get"]:
            return get()
        case ["mac", host, mac]:
            return learn(host, mac)
        case ["forget"]:
            if LOGIN.forget():
                events.event("remembered password forgotten")
        case _:
            print("usage: remember.sh store USER | get | mac HOST MAC | forget", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
