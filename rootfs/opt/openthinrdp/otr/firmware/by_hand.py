"""The firmware an administrator removed: it never comes back by itself. apt writes who asked for a change through sudo
(Requested-By) and the command: "apt" is typed by a person, in a shell of root too; the device uses apt-get."""

import gzip
import re
import zlib
from pathlib import Path

from .. import files, paths

REMOVED = paths.STATE / "firmware-by-hand"  # a file of ours: apt drops its history after a year
HISTORY = Path("/var/log/apt")
CHANGE = re.compile(r"^(Install|Reinstall|Upgrade|Purge|Remove): (.*)$", re.MULTILINE)


def _log(path: Path) -> bytes:
    """Nothing of one that a power cut left broken: the others still say what was removed."""
    try:
        data = path.read_bytes()
        return gzip.decompress(data) if path.suffix == ".gz" else data
    except (OSError, EOFError, zlib.error):
        return b""


def _history() -> str:
    """The oldest first: history.log.12.gz ... history.log.1.gz, history.log."""
    logs = HISTORY.glob("history.log*")
    oldest_first = sorted(logs, key=lambda log: int((re.findall(r"\d+", log.name) or ["0"])[0]), reverse=True)
    return b"\n".join(map(_log, oldest_first)).decode(files.ENCODING, files.ERRORS)


def removed() -> set[str]:
    """Those not installed again by hand since."""
    before = set((files.read(REMOVED) or "").split())
    now = set(before)
    for change in _history().split("\nEnd-Date:"):
        if "\nRequested-By:" not in change and "\nCommandline: apt " not in change:
            continue
        for verb, packages in CHANGE.findall(change):
            names = set(re.findall(r"(firmware-[a-z0-9.+-]+):", packages))
            now = now | names if verb in ("Purge", "Remove") else now - names
    if now != before:
        files.write(REMOVED, "".join(f"{name}\n" for name in sorted(now)))
    return now
