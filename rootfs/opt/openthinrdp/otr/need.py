"""run need PART [check]: a part of Debian a device gets the first time it is used, so that the image stays small. 0: it
is there; 1: it is not (check), or could not be installed (no Internet, no room on the disk). On a live stick with its
settings partition it stays on the stick; without one it is installed again at every start."""

import sys

from . import apt, files, paths
from .events import event

PARTS = {
    "chromium": ("chromium", "fonts-liberation2", "fonts-noto-color-emoji"),
    "bluetooth": ("bluez", "libspa-0.2-bluetooth"),
    "smartcard": ("pcscd", "libccid", "opensc", "pcsc-tools"),
    "wireguard": ("wireguard-tools",),
    "openvpn": ("openvpn",),
}
LOCK = paths.RUN / "openthinrdp-need.lock"
WAIT = 900  # seconds for another part being installed


def missing(part: str) -> list[str]:
    """The packages of PART that are not on the device."""
    there = apt.installed()
    return [package for package in PARTS[part] if package not in there]


def install(part: str) -> bool:
    if not missing(part):
        return True
    with files.locked(LOCK, WAIT) as mine:
        # looked at again: another program may have installed them while this one waited
        if not mine or not (packages := missing(part)):
            return mine
        event(f"installing {part} (first use): {' '.join(packages)}")
        apt.refresh()  # a device installed offline, or a live system, may have no lists
        log = paths.LOG / f"need-{part}.log"
        try:
            apt.add(*packages, log=log)
        except apt.Refused as why:
            event(f"{part} could not be installed: {why} ({' '.join(packages)})")
            return False
        log.unlink(missing_ok=True)
        event(f"{part} installed")
        return True


def main(arguments: list[str]) -> int:
    match arguments:
        case [part] if part in PARTS:
            return 0 if install(part) else 1
        case [part, "check"] if part in PARTS:
            return 1 if missing(part) else 0
        case _:
            print(f"usage: run need {'|'.join(PARTS)} [check]", file=sys.stderr)
            return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
