"""run usb.eject, for the button above the session: the sticks mounted here removed safely. FreeRDP takes the drive away
from Windows when its folder goes. A line for each: "OK NAME" removed, "BUSY NAME" for one Windows still has a file open
on, left as it is."""

import contextlib
import re
from pathlib import Path

from .. import hardware, shell
from ..events import event
from . import MEDIA, mounted


def unmount(where: str) -> bool:
    shell.succeeds("sync", "-f", where)  # what is written stays written, also on a stick still in use
    if not shell.succeeds("umount", where):
        return False
    with contextlib.suppress(OSError):
        Path(where).rmdir()
    return True


def main() -> None:
    disks: dict[str, bool] = {}  # nothing of it is in use
    for partition, where in mounted():
        if not re.match("sd[a-z]", partition):
            continue
        name, disk = where.removeprefix(MEDIA), partition.rstrip("0123456789")
        free = unmount(where)
        disks[disk] = disks.get(disk, True) and free
        print("OK" if free else "BUSY", name, flush=True)
        said = f"removed safely ({name})" if free else f"still in use ({name}): not removed"
        event(f"USB storage {partition} {said}")
    for disk in (disk for disk, free in disks.items() if free):
        # its light goes out; it comes back only when it is plugged in again
        with contextlib.suppress(OSError):
            (hardware.SYS / "block" / disk / "device/delete").write_text("1\n")


if __name__ == "__main__":
    main()
