"""The machines that tell when the desktop of the user is ready: only there does its silence mean it was not."""

from pathlib import Path


def _file() -> Path:
    return Path.home() / ".openthinrdp-shell-seen"


def seen(machine: str) -> bool:
    try:
        return machine in _file().read_text().splitlines()
    except OSError:
        return False


def remember(machine: str) -> None:
    with _file().open("a") as known:
        known.write(f"{machine}\n")
