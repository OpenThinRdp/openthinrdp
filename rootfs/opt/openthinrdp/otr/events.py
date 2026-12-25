"""The events of the device: one line each, read by the report and by who looks at the device."""

import contextlib
import os
import time
from collections.abc import Callable
from pathlib import Path

from . import files, paths

TIME = "%Y-%m-%d %H:%M:%S"  # of an event, and of every time a report and the statistics write or read
MINUTE = "%Y-%m-%d %H:%M"  # of the heads a person reads
STAMP = "%Y-%m-%dT%H:%M"  # of the values of a report that are one word
UTC = "%Y-%m-%dT%H:%M:%SZ"  # of the time the devices are compared by
LOCK_WAIT = 2  # seconds
LARGEST = 4_000_000  # bytes
LONGEST = 2000  # characters of a line, for who reads them


def event(text: str) -> None:
    line = f"{time.strftime(TIME)} {' '.join(text.splitlines())}\n"
    try:
        with open(paths.EVENTS, "ab") as f:
            # shorten() takes it too. The kiosk account may hold it for ever: then written all the same, an added line
            # is whole
            files.take(f, LOCK_WAIT)
            f.write(files.to_bytes(line))
    except OSError:
        pass  # a full disk stops no work


def read(reading: Callable[[Path], str | None] = files.read) -> list[str]:
    """The events, the oldest first. The kiosk writes this file too: a line of any length would hold up who looks for
    something in it, and fill a report. READING files.old: OSError for
    who marks them as seen."""
    return [line[:LONGEST] for line in files.lines(reading(paths.EVENTS))]


def once(mark: Path, about: str, said: str = "") -> None:
    """The event SAID (else ABOUT itself), unless the last one was ABOUT the same: MARK remembers it. "" forgets it."""
    about = about.strip()
    if not about:
        mark.unlink(missing_ok=True)
    elif files.value(mark) != about:
        with contextlib.suppress(OSError):  # a full disk: said again the next time
            files.write(mark, f"{about}\n")
        event(said or about)


def shorten(log: Path | None = None, over: int = 3000, keep: int = 2000) -> None:
    """LOG, of events when none is named, never grows past OVER lines nor LARGEST bytes. The same file, which the kiosk
    writes too, under the lock of its writers."""
    try:
        with open(log or paths.EVENTS, "r+b") as f:
            if not files.take(f, LOCK_WAIT):
                return
            size = f.seek(0, os.SEEK_END)
            f.seek(max(0, size - LARGEST))  # never more of it in memory
            lines = f.readlines()[1 if size > LARGEST else 0 :]  # the first one of a cut file is half
            if size > LARGEST or len(lines) > over:
                f.seek(0)
                f.writelines(lines[-keep:])
                f.truncate()
    except OSError:
        pass
