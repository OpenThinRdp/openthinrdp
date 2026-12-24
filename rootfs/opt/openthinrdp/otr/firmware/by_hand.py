"""The firmware an administrator removed: it never comes back by itself. apt writes who asked for a change ("sudo apt
purge", as Requested-By), and the changes of the device itself have nobody there."""

import gzip
import re
from pathlib import Path

from .. import files, paths

REMOVED = paths.STATE / "firmware-by-hand"  # a file of ours: apt drops its history after a year
HISTORY = Path("/var/log/apt")
CHANGE = re.compile(r"^(Install|Reinstall|Upgrade|Purge|Remove): (.*)$", re.MULTILINE)


def _history() -> str:
    """The oldest first: history.log.12.gz ... history.log.1.gz, history.log."""
    logs = HISTORY.glob("history.log*")
    oldest_first = sorted(logs, key=lambda log: int((re.findall(r"\d+", log.name) or ["0"])[0]), reverse=True)
    texts = (gzip.decompress(log.read_bytes()) if log.suffix == ".gz" else log.read_bytes() for log in oldest_first)
    return b"\n".join(texts).decode(files.ENCODING, files.ERRORS)


def removed() -> set[str]:
    """Those not installed again by hand since."""
    before = set((files.read(REMOVED) or "").split())
    now = set(before)
    for change in _history().split("\nEnd-Date:"):
        if "\nRequested-By:" not in change:
            continue
        for verb, packages in CHANGE.findall(change):
            names = set(re.findall(r"(firmware-[a-z0-9.+-]+):", packages))
            now = now | names if verb in ("Purge", "Remove") else now - names
    if now != before:
        files.write(REMOVED, "".join(f"{name}\n" for name in sorted(now)))
    return now
