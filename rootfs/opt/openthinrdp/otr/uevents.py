"""What the kernel announces: a device plugged in or out, a monitor connected."""

import asyncio
import errno
import socket
from typing import Self

KERNEL = 15  # NETLINK_KOBJECT_UEVENT; its group 1 is the kernel, open to every user


class Changes:
    """The changes of one subsystem (usb, drm...), its socket closed at the end of a "with"."""

    def __init__(self, subsystem: str) -> None:
        self.subsystem = subsystem
        self.kernel = socket.socket(socket.AF_NETLINK, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK, KERNEL)
        self.kernel.bind((0, 1))

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.kernel.close()

    async def next(self) -> dict[str, str]:
        """ACTION, DEVPATH, DEVTYPE and the rest; empty when so many came at once that some were lost."""
        while True:
            try:
                message = await asyncio.get_running_loop().sock_recv(self.kernel, 65536)
            except OSError as e:
                if e.errno != errno.ENOBUFS:
                    raise
                return {}
            said = dict(line.split("=", 1) for line in message.decode(errors="replace").split("\0") if "=" in line)
            if said.get("SUBSYSTEM") == self.subsystem:
                return said
