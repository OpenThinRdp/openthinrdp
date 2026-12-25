"""The machines that tell when the desktop of the user is ready: only there does its silence mean it was not."""

from pathlib import Path

from .. import events, files


def _file() -> Path:
    return Path.home() / ".openthinrdp-shell-seen"


def seen(machine: str) -> bool:
    try:
        return machine in files.lines(_file().read_text())
    except OSError:
        return False


def remember(machine: str) -> None:
    try:
        with _file().open("a") as known:
            known.write(f"{machine}\n")
    except OSError as why:  # a full disk: the session goes on
        events.event(f"desktop of {machine} ready, not noted: {why}")
