"""run usb.eject, for the button above the session: the sticks mounted here removed safely. FreeRDP takes the drive away
from Windows when its folder goes. A line for each: "OK NAME" removed, "BUSY NAME" for one Windows still has a file open
on, left as it is."""

import contextlib
import re
import sys
from pathlib import Path

from .. import events, hardware, shell
from . import MEDIA, disks, mounted


def unmount(where: str) -> bool:
    shell.succeeds("sync", "-f", where)  # what is written stays written, also on a stick still in use
    if not shell.succeeds("umount", where):
        return False
    with contextlib.suppress(OSError):
        Path(where).rmdir()
    return True


def main() -> int:
    """1: nothing could be looked at, so nothing was removed."""
    free_disks: dict[str, bool] = {}  # nothing of it is in use
    if (system := disks.system_blocks()) is None:
        events.event("USB storage not removed: the disks of the device cannot be read")
        return 1
    for partition, where in mounted():
        if not re.match("sd[a-z]", partition) or partition in system:  # switched off, the system would be gone
            continue
        name, disk = where.removeprefix(MEDIA), partition.rstrip("0123456789")
        free = unmount(where)
        free_disks[disk] = free_disks.get(disk, True) and free
        print("OK" if free else "BUSY", name, flush=True)
        said = f"removed safely ({name})" if free else f"still in use ({name}): not removed"
        events.event(f"USB storage {partition} {said}")
    for disk in (disk for disk, free in free_disks.items() if free):
        # its light goes out; it comes back only when it is plugged in again
        with contextlib.suppress(OSError):
            (hardware.SYS / "block" / disk / "device/delete").write_text("1\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
