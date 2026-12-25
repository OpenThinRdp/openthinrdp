"""run usb.touch VID:PID, from udev (72-openthinrdp-touch.rules): a touch screen noted, so that the kiosk knows it for
one while it is unplugged too: never passed whole, its touches go through the RDP channel."""

import re
import sys

from .. import events, files, paths, redirect
from ..settings import values

LOCK = paths.RUN / "openthinrdp-touch.lock"  # two plugged in at the same moment: no line lost, none twice
LOCK_WAIT = 10  # seconds


def note(ident: str) -> None:
    redirect.TOUCH_SEEN.parent.mkdir(parents=True, exist_ok=True)
    with files.locked(LOCK, LOCK_WAIT) as mine:
        if not mine:  # written without the lock, a line of the other one could be lost
            events.event(f"USB: touch screen {ident} not noted, another one is still being noted")
            return
        known = files.read(redirect.TOUCH_SEEN) or ""
        if re.fullmatch(values.USB_ID, ident) and ident not in known.split():
            files.write(redirect.TOUCH_SEEN, f"{known}{ident}\n")


def main(arguments: list[str]) -> int:
    match arguments:
        case [ident]:
            note(ident)
        case _:
            print("usage: run usb.touch VID:PID", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
