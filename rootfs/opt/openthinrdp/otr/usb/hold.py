"""The USB devices that go to Windows whole wait until the remote desktop is up (the session asks, through otrd).

    run usb.hold hold VID:PID...   the hub port of every connected device with one of these ids switched off, as if it
                                   were unplugged; back by itself after 2 minutes, whatever happens
    run usb.hold release           the ports on again: the devices are found as just plugged in, and FreeRDP
                                   (/usb:auto) passes them to Windows

Windows starts the devices and the display of a session together: a device that hangs then holds Plug and Play for 60 s,
the display cannot report ready, and Windows closes the session (reason 15). Arriving after the desktop, it fails on its
own, as on a physical PC. The port, not the device: one only deauthorized (authorized=0) is still listed by libusb,
FreeRDP takes it without a configuration, and given back it raises no "plugged in" event."""

import contextlib
import re
import sys
from pathlib import Path

from .. import files, hardware, paths, redirect, shell
from ..settings import values

LONGEST = 120  # seconds
UNIT = "openthinrdp-usb-release"
PORT = re.compile(r"/devices/(?:[A-Za-z0-9:._-]+/)*[A-Za-z0-9:._-]+-port[0-9]+")  # in /sys
TYPED_ON = {(redirect.HID, "01"), (redirect.HID, "02")}  # a keyboard, a mouse


def _switch(port: str) -> Path | None:
    """The switch of a port named in USB_HELD; None for anything that is not a hub port of /sys."""
    inside = port.removeprefix(str(hardware.SYS))
    if inside == port or not PORT.fullmatch(inside) or ".." in inside:
        return None
    switch = hardware.SYS / inside.lstrip("/") / "disable"
    return switch if switch.is_file() else None


def release() -> None:
    for port in set(files.value(paths.USB_HELD).split()):
        if switch := _switch(port):
            with contextlib.suppress(OSError):  # its device is gone: the others are still given back
                switch.write_text("0\n")
    paths.USB_HELD.unlink(missing_ok=True)


def hold(ids: list[str]) -> None:
    """Never the disk of the running system nor what the person types on, whatever is asked."""
    release()  # what a connection before this one left
    shell.succeeds("systemctl", "stop", f"{UNIT}.timer")
    ports = []
    for device in redirect.read_usb():
        port = (hardware.SYS / "bus/usb/devices" / device.port / "port").resolve()
        wanted = device.id in ids and not device.system and not TYPED_ON & set(device.interfaces)
        if wanted and (port / "disable").is_file():
            ports.append(port)
    if not ports:
        return
    # written down, and the way back armed, before the first port goes off: none stays off after an error on a later one
    files.write(paths.USB_HELD, "".join(f"{port}\n" for port in ports))
    if not shell.apart(UNIT, paths.HOME / "run", "usb.hold", "release", options=(f"--on-active={LONGEST}",)):
        paths.USB_HELD.unlink()
        return
    for port in ports:
        (port / "disable").write_text("1\n")


def main(arguments: list[str]) -> int:
    match arguments:
        case ["hold", *ids]:
            if wrong := next((i for i in ids if not re.fullmatch(values.USB_ID, i)), None):
                print(f"not a VID:PID: {wrong}", file=sys.stderr)
                return 2
            hold(ids)
        case ["release"]:
            release()
            shell.succeeds("systemctl", "stop", f"{UNIT}.timer")
        case _:
            print("usage: run usb.hold hold VID:PID... | release", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
