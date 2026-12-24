"""The USB devices that go to Windows whole wait until the remote desktop is up (the session asks, through otrd).

    run usb.hold hold VID:PID...   the hub port of every connected device with one of these ids switched off, as if it
                                   were unplugged; back by itself after 2 minutes, whatever happens
    run usb.hold release           the ports on again: the devices are found as just plugged in, and FreeRDP
                                   (/usb:auto) passes them to Windows

Windows starts the devices and the display of a session together: a device that hangs then holds Plug and Play for 60 s,
the display cannot report ready, and Windows closes the session (reason 15). Arriving after the desktop, it fails on its
own, as on a physical PC. The port, not the device: one only deauthorized (authorized=0) is still listed by libusb,
FreeRDP takes it without a configuration, and given back it raises no "plugged in" event."""

import re
import sys

from .. import files, hardware, paths, redirect, shell
from ..settings import values

HELD = paths.RUN / "openthinrdp-usb-held"  # the ports switched off; the session looks at it too
LONGEST = 120  # seconds
UNIT = "openthinrdp-usb-release"
PORT = re.compile(r"/devices/(?:[A-Za-z0-9:._-]+/)*[A-Za-z0-9:._-]+-port[0-9]+")  # in /sys
TYPED_ON = {(redirect.HID, "01"), (redirect.HID, "02")}  # a keyboard, a mouse


def release() -> None:
    for port in set(files.value(HELD).split()):
        inside = port.removeprefix(str(hardware.SYS))
        if inside != port and PORT.fullmatch(inside) and ".." not in inside:
            switch = hardware.SYS / inside.lstrip("/") / "disable"
            if switch.is_file():
                switch.write_text("0\n")
    HELD.unlink(missing_ok=True)


def hold(ids: list[str]) -> None:
    """Never the disk of the running system nor what the person types on, whatever is asked."""
    release()  # what a connection before this one left
    shell.succeeds("systemctl", "stop", f"{UNIT}.timer")
    held = []
    for device in redirect.read_usb():
        port = (hardware.SYS / "bus/usb/devices" / device.port / "port").resolve()
        if device.id not in ids or device.system or TYPED_ON & set(device.interfaces):
            continue
        if (port / "disable").is_file():
            (port / "disable").write_text("1\n")
            held.append(f"{port}\n")
    if held:
        HELD.write_text("".join(held))
        shell.apart(UNIT, paths.HOME / "run", "usb.hold", "release", options=(f"--on-active={LONGEST}",))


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
