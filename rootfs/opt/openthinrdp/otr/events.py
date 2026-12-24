"""The events of the device: one line each, read by the report and by who looks at the device."""

import time
from pathlib import Path

from . import files, paths


# seconds for another writer. The kiosk account writes the log too and can hold its lock: root never waits for ever
LOCK_WAIT = 5


def event(text: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {' '.join(text.splitlines())}\n"
    try:
        with open(paths.EVENTS, "ab") as f:
            files.take(f, LOCK_WAIT)  # shorten() takes it too; held for longer: written all the same
            f.write(files.to_bytes(line))
    except OSError:
        pass  # a full disk stops no work


def once(mark: Path, about: str, said: str = "") -> None:
    """The event SAID (else ABOUT itself), unless the last one was ABOUT the same: MARK remembers it. "" forgets it."""
    about = about.strip()
    if not about:
        mark.unlink(missing_ok=True)
    elif files.value(mark) != about:
        files.write(mark, f"{about}\n")
        event(said or about)


def shorten(log: Path | None = None, over: int = 3000, keep: int = 2000) -> None:
    """LOG, of events when none is named, never grows past OVER lines. The same file, which the kiosk writes too, under
    the lock of its writers."""
    try:
        with open(log or paths.EVENTS, "r+b") as f:
            mine = files.take(f, LOCK_WAIT)
            lines = f.readlines()
            if mine and len(lines) > over:
                f.seek(0)
                f.writelines(lines[-keep:])
                f.truncate()
    except OSError:
        pass
