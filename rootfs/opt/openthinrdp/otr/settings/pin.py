"""The hash of the PIN of the settings: in a file of root, never in the settings files anyone can read.

run settings.pin check | migrate (otrd, the boot, otr/apply.py, install.sh). The value is
pbkdf2-sha256:<iterations>:<salt>:<key>. The plain SHA-256 of the oldest settings is not taken by a save any more; one
already on a device keeps working, and the salted form takes its place the first time the right PIN is typed."""

import contextlib
import enum
import hashlib
import hmac
import os
import re
import sys
import time
from pathlib import Path

from .. import conf, device, events, files, paths

OWN = paths.ETC / "settings-pin"
SITE = paths.ETC / "settings-pin-site"
KEY = "SETTINGS_PIN_SHA256"
FAILS = paths.STATE / "pin-fails"  # "wrong-in-a-row time-of-the-last rounds"
LOCK = paths.RUN / "openthinrdp-pin.lock"
LOCK_WAIT = 30  # seconds for another try
HANDBACK = paths.RUN / "openthinrdp-pin-handback"  # the hash went back into the settings, for an older version
TRIES, ROUNDS = 5, 600000


class Verdict(enum.Enum):
    """What the PIN typed is, and the key of the text that says why it is not taken."""

    RIGHT = ""  # or none is set
    WRONG = "BAD_PIN_NEEDED"
    LOCKED = "BAD_PIN_LOCKED"


def _place() -> Path | None:
    """The file with the hash that counts: the device's own, else the organization's; None = the settings files."""
    return next((file for file in (OWN, SITE) if file.exists()), None)


def _held(file: Path) -> str:
    """The hash in FILE; an empty one = no PIN. OSError: one that cannot be read now is not "no PIN"."""
    return "".join(files.old(file).split())


def saved(settings: conf.Layers) -> str:
    return _held(place) if (place := _place()) else settings.get(KEY)


def base(settings: conf.Layers) -> str:
    """The one of the organization."""
    return _held(SITE) if SITE.exists() else settings.base(KEY)


def is_set(settings: conf.Layers) -> bool:
    """Whether one is asked, for who cannot read the hash (the kiosk)."""
    return place.stat().st_size > 0 if (place := _place()) else bool(settings.get(KEY))


def store(value: str, settings: conf.Layers) -> None:
    """A PIN like the organization's leaves no file of the device's own."""
    if value == base(settings):
        OWN.unlink(missing_ok=True)
    else:
        files.write(OWN, value, 0o600)


def _derived(typed: str, salt: bytes, rounds: int) -> str:
    return hashlib.pbkdf2_hmac("sha256", files.to_bytes(typed)[:256], salt, rounds).hex()


def matches(stored: str, typed: str) -> bool:
    """Compared in constant time."""
    if stored.startswith("pbkdf2-sha256:"):
        try:
            _, rounds, salt, key = stored.split(":")
            found = _derived(typed, bytes.fromhex(salt), int(rounds))
        except ValueError:
            return False
    else:
        key, found = stored, hashlib.sha256(files.to_bytes(typed)[:256]).hexdigest()
    return hmac.compare_digest(found.encode(), files.to_bytes(key))


def _upgrade(stored: str, typed: str) -> None:
    """The right PIN was typed: the salted form takes the place of a plain hash, in the file that had it."""
    if not re.fullmatch(r"[0-9a-fA-F]{64}", stored):
        return
    salt = os.urandom(16)
    with contextlib.suppress(OSError):
        salted = f"pbkdf2-sha256:{ROUNDS}:{salt.hex()}:{_derived(typed, salt, ROUNDS)}"
        if saved(conf.Layers()) != stored:  # another PIN was saved while this one was worked out
            return
        files.write(_place() or OWN, salted, 0o600)
        events.event("settings: the PIN hash is in the salted form now")


def from_input() -> str:
    """The PIN on the standard input, never among the arguments: every account reads those."""
    return sys.stdin.buffer.readline(256).decode(files.ENCODING, files.ERRORS).rstrip("\n")


def check(typed: str, asked_by: str) -> Verdict:
    """LOCKED after five wrong in a row: a minute without tries, twice as long at each new round of five, at most an
    hour. The count is read and written under a lock: tries made together all count."""
    with files.locked(LOCK, LOCK_WAIT) as mine:
        return _check(typed, asked_by) if mine else Verdict.LOCKED


def _counted(now: int) -> tuple[int, int, int]:
    """FAILS as it is now. A time of the future (the clock was put back) is now, and kept so: else the lock would last
    until the clock got there. OSError: it cannot be read, which is not "none wrong"."""
    try:
        wrong, last, rounds = (int(word) for word in files.old(FAILS).split())
    except ValueError:
        return 0, 0, 0
    if last > now:
        with contextlib.suppress(OSError):
            files.write(FAILS, f"{wrong} {now} {rounds}\n")
    return wrong, min(last, now), rounds


def _check(typed: str, asked_by: str) -> Verdict:
    migrate()
    try:
        stored = saved(conf.Layers())
    except OSError as why:
        events.event(f"settings: the PIN cannot be read ({why.strerror}), none is taken")
        return Verdict.LOCKED
    if not stored:
        return Verdict.RIGHT
    now = int(time.time())
    try:
        wrong, last, rounds = _counted(now)
    except OSError as why:
        events.event(f"settings: the wrong PINs cannot be counted ({why}), none is taken")
        return Verdict.LOCKED
    if wrong >= TRIES and now - last < min(60 << min(rounds, 6), 3600):
        return Verdict.LOCKED
    if not typed:
        return Verdict.WRONG
    if wrong >= TRIES:
        wrong, rounds = 0, rounds + 1
    try:
        FAILS.parent.mkdir(parents=True, exist_ok=True)
        files.write(FAILS, f"{wrong + 1} {now} {rounds}\n")  # before it is tried: what cannot be counted is not
    except OSError as why:
        events.event(f"settings: the wrong PINs cannot be counted ({why}), none is taken")
        return Verdict.LOCKED
    if matches(stored, typed):
        FAILS.unlink()
        _upgrade(stored, typed)
        return Verdict.RIGHT
    events.event(f"settings: wrong PIN ({asked_by} for the kiosk account)")
    return Verdict.WRONG


def _rewrite(file: Path, add: str = "") -> None:
    """FILE without its PIN lines, with ADD at the end; its mode stays."""
    lines = [line for line in files.old(file).split("\n") if not line.startswith(f"{KEY}=")]
    text = "\n".join(lines)
    if add:
        text = f"{text.rstrip('\n')}\n{add}\n".lstrip("\n")
    files.write(file, text, file.stat().st_mode & 0o777 if file.exists() else 0o644)


def migrate() -> None:
    """A hash that came in a settings file (a site.conf of an update or of the site stick, a device of before 0.5.0)
    goes to its file of root. Not while an older version it was handed back to is being installed."""
    if os.getuid() or (HANDBACK.exists() and device.updating() is not None):
        return
    for settings_file, own in ((paths.CONF, OWN), (paths.SITE, SITE)):
        found = [line for line in (files.read(settings_file) or "").split("\n") if line.startswith(f"{KEY}=")]
        if found:
            with contextlib.suppress(OSError):
                files.write(own, found[0].partition("=")[2].replace("\r", "").strip(" "), 0o600)
                _rewrite(settings_file)


def hand_back() -> None:
    """Going back to a version from before the files of root (before 0.5.0): it reads the hash from the settings,
    without this they would open with no PIN. What that version changes is what counts at the next update (migrate).
    OSError: not done."""
    HANDBACK.touch()
    for own, settings_file in ((OWN, paths.CONF), (SITE, paths.SITE)):
        if own.exists():
            _rewrite(settings_file, f"{KEY}={_held(own)}")
            own.unlink()


def main(arguments: list[str]) -> int:
    match arguments:
        case ["check"]:
            said = {Verdict.RIGHT: "ok", Verdict.WRONG: "wrong", Verdict.LOCKED: "locked"}
            print(said[check(from_input(), "settings.pin")])
        case ["migrate"]:
            migrate()
        case _:
            print("usage: run settings.pin check | migrate", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
