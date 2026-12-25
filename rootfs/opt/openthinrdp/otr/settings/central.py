"""What the management folder sets for this device: the last copies the report took, and how the device is set up."""

import re

from pathlib import Path

from .. import conf, files, paths

PENDING = paths.STATE / "local-pending.conf"  # changed here with the PIN, for the file of this device in the folder
SCOPES = ("common", "group", "host")  # of the files of the folder, each counts more than the one before


def parse(text: str) -> dict[str, str]:
    """A file of the folder, written by the manager or by hand: spaces around the = and the lines, the last line of a
    key wins (the settings files of the device are read by conf.parse)."""
    lines = re.findall(r"^[ \t]*([A-Z][A-Z0-9_]*)[ \t]*=(.*)$", text.removeprefix("\ufeff"), re.MULTILINE)
    # stripped by hand: an expression for the spaces at the end takes the square of the time on a long run of them
    return {key: value.strip(" \t\r") for key, value in lines}


def managed() -> bool:
    try:
        return (paths.STATE / "central-common.conf").stat().st_size > 0  # only root reads it
    except OSError:
        return False


def copies() -> dict[str, str]:
    """The last good copies of the files of the folder the report took, by scope."""
    return {s: text for s in SCOPES if (text := files.read(paths.STATE / f"central-{s}.conf")) is not None}


def unread(*more: Path) -> str:
    """The name of the first of the copies, or of MORE, that is there and cannot be read now; "" for none."""
    for file in (*(paths.STATE / f"central-{s}.conf" for s in SCOPES), *more):
        try:
            files.old(file)
        except OSError:
            return file.name
    return ""


def keys() -> set[str] | None:
    """The keys the folder sets; None when the device follows no folder."""
    if not (found := copies()):
        return None
    return {key for copy in found.values() for key in parse(copy)}


def names() -> set[str]:
    """The same for who is not root: the names alone, without what they are set to."""
    return set((files.read(paths.STATE / "central-keys") or "").split())


def keep_pending(changed: dict[str, str]) -> None:
    lines = [line for line in files.lines(files.old(PENDING)) if line.partition("=")[0] not in changed]
    files.write(PENDING, "".join(f"{line}\n" for line in [*lines, *(f"{k}={v}" for k, v in changed.items())]), 0o600)


def setup_kind(settings: conf.Layers) -> str:
    """domain, workgroup, or "" while nothing says it."""
    if (chosen := settings.get("SETUP")) in ("domain", "workgroup"):
        return chosen
    of_a_domain = ("DOMAIN", "LOAD_BALANCE_INFO", "BROKER_FALLBACK", "MGMT_SHARE")
    if any(settings.get(k) for k in of_a_domain) or settings.get("DOT1X") in ("peap", "tls"):
        return "domain"
    return "workgroup" if settings.get("BROKER") else ""
