"""What of the thin client goes to Windows: USB devices whole, serial ports, the touch screen. Webcams and sound devices
stay here: passed whole over USB they reach the console session of the virtual machine, not the remote one (no
microphone in a call)."""

import asyncio
import errno
import fcntl
import re
import struct
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from . import conf, events, files, hardware, paths, shell
from .settings import values
from .usb import HID, SMARTCARD, SOUND, STORAGE, VIDEO, disks, listed, only_storage

DEV = Path("/dev")
# seconds after the window before FreeRDP takes a USB device: Windows starts the devices of a new session together with
# its display, and one that hangs then makes it close the session
USB_DELAY = 15
TOUCH_SEEN = paths.STATE / "touch-usb"  # written by otr/usb/touch.py
# A device with such an interface stays here: (class, HID boot protocol). One line each.
STAYS = {
    ("09", ""): "hub",
    ("e0", ""): "Bluetooth",
    (SMARTCARD, ""): "smart card reader: it goes with /smartcard, pcscd owns it",
    (SOUND, ""): "sound: the audio channels carry it",
    (VIDEO, ""): "camera: the camera channel carries it",
    (HID, "01"): "keyboard",
    (HID, "02"): "mouse",
}
CONNECT = 0x5517  # USBDEVFS_CONNECT: the kernel attaches its driver again


@dataclass(frozen=True)
class UsbDevice:
    port: str  # 1-4.2: where it is plugged in
    id: str  # vendor:product
    product: str = ""
    interfaces: tuple[tuple[str, str], ...] = ()  # class, protocol (only for HID)
    network: bool = False  # an adapter of the device: without it there is no session
    touch: bool = False  # its touches go through the RDP channel
    system: bool = False  # the running system is on it
    unbound: tuple[int, ...] = ()  # sound and video interfaces left without their driver
    node: str = ""  # /dev/bus/usb/BBB/DDD


@dataclass(frozen=True)
class Devices:
    """What one connection gets."""

    usb: str = ""  # the /usb option of FreeRDP
    serial: tuple[str, ...] = ()
    touch: bool = False
    smartcard: bool = False  # PC/SC is there: without it FreeRDP fails at every call of Windows to a reader


def touch_ids() -> set[str]:
    """Touch screens: the ones udev noted when they appeared, and the input devices the kernel marks as direct."""
    found = set((files.read(TOUCH_SEEN) or "").lower().split())
    for entry in hardware.SYS.glob("class/input/input*"):
        properties = hardware.read(entry / "properties")
        if (
            re.fullmatch("[0-9a-fA-F]+", properties)
            and int(properties, 16) & 2
            and (device := hardware.usb_above(entry / "device"))
        ):
            found.add(hardware.usb_id(device))
    return {i for i in found if re.fullmatch(values.USB_ID, i)}


def _node(folder: Path) -> str:
    """Where a program reaches the device of FOLDER, "" when it has no number."""
    bus, number = hardware.read(folder / "busnum"), hardware.read(folder / "devnum")
    if not (files.digits(bus) and files.digits(number)):
        return ""
    return str(DEV / "bus/usb" / f"{int(bus):03}" / f"{int(number):03}")


def _device(found: hardware.Usb, *, network: bool, touch: bool, system: bool) -> UsbDevice:
    folder = found.path
    interfaces, unbound = [], []
    for entry in sorted(folder.glob("*:*")):
        if not (kind := hardware.read(entry / "bInterfaceClass")):
            continue
        interfaces.append((kind, hardware.read(entry / "bInterfaceProtocol") if kind == HID else ""))
        if kind in (SOUND, VIDEO) and hardware.driver(entry) in ("", "usbfs"):
            unbound.append(int(hardware.read(entry / "bInterfaceNumber") or "0", 16))
    node = _node(folder)
    return UsbDevice(
        port=folder.name,
        id=found.ident,
        product=found.name,
        interfaces=tuple(interfaces),
        network=network,
        touch=touch,
        system=system,
        unbound=tuple(unbound),
        node=node,
    )


def _of_the_system(found: hardware.Usb, blocks: set[str] | None) -> bool:
    """BLOCKS: disks.system_blocks(). When they cannot be read, any storage may be the system's."""
    if blocks is None:
        return STORAGE in found.interfaces
    return any(hardware.usb_of(hardware.SYS / "class/block" / block) == found.ident for block in blocks)


def read_usb() -> list[UsbDevice]:
    """The USB devices plugged in now, hubs aside."""
    adapters = {hardware.usb_above(a) for a in hardware.SYS.glob("class/net/*/device")}
    touch, blocks = touch_ids(), disks.system_blocks()
    return [
        _device(u, network=u.path.resolve() in adapters, touch=u.ident in touch, system=_of_the_system(u, blocks))
        for u in hardware.usb()
    ]


def _serves_here(device: UsbDevice) -> bool:
    """An adapter, a touch screen, or "Hub Controller": the service chip of the hubs in some monitors, a driver error
    in Windows."""
    return device.network or device.touch or device.product == "Hub Controller"


def goes_whole(device: UsbDevice, *, auto: bool) -> bool:
    """With no list: every device but those that are of use here. AUTO: a device that is only storage stays, as a
    drive."""
    kinds = (kind for kind, _ in device.interfaces)
    return (
        not any(i in STAYS for i in device.interfaces)
        and not _serves_here(device)
        and not (auto and only_storage(kinds))
    )


def kept_ids(devices: Sequence[UsbDevice], named: set[str], local: set[str], touched: set[str]) -> set[str]:
    """What never goes to Windows. In every case USB_LOCAL, the disk of the system and the smart card readers; adapters,
    touch screens and hub chips unless the site names them (NAMED = USB_REDIRECT). TOUCHED: the touch screens known,
    unplugged ones too."""
    never = {d.id for d in devices if d.system or (SMARTCARD, "") in d.interfaces} | local
    own = {d.id for d in devices if _serves_here(d)} | touched
    return {i for i in never | (own - named) if re.fullmatch(values.USB_ID, i)}


def usb_ids(devices: Sequence[UsbDevice], mode: str, named: set[str], kept: set[str]) -> list[str]:
    """The ids FreeRDP is given. NAMED = USB_REDIRECT, KEPT = kept_ids()."""
    ruled = {d.id for d in devices if mode not in ("disks", "list") and goes_whole(d, auto=mode == "auto")}
    return sorted(i for i in (named | ruled) - kept if re.fullmatch(values.USB_ID, i))


def usb_option(ids: Sequence[str], mode: str, kept: set[str]) -> str:
    """ "list": those and no other, also when plugged in later. Else every device, also plugged in later, but the KEPT
    ones ("not:") and by FreeRDP's filter (the classes of STAYS; storage too with disks and auto, which mount it here);
    a device that restarts in another mode is passed again."""
    named = "#".join(ids)
    if mode == "list":
        return f"/usb:id:{named},delay:{USB_DELAY}" if named else ""
    options = ["auto"]
    if named:
        options.append(f"id:{named}")
    if kept:
        options.append(f"not:{'#'.join(sorted(kept))}")
    storage = "#08" if mode in ("disks", "auto") else ""
    return f"/usb:{','.join(options)},filter:03#09#0b#e0#01#0e{storage},delay:{USB_DELAY}"


def serial_ports(whole: Sequence[str]) -> tuple[str, ...]:
    """The ports given as COM ports: not those of an adapter that goes to Windows WHOLE, which takes its driver, nor a
    console of the device (ttyS0 is the serial one of a Raspberry Pi)."""
    consoles = files.value(hardware.SYS / "class/tty/console/active").split()
    found = (p for pattern in ("ttyUSB*", "ttyACM*", "ttyS0") for p in sorted(DEV.glob(pattern)))
    ports, ttys = (p for p in found if p.name not in consoles), hardware.SYS / "class/tty"
    return tuple(str(p) for p in ports if hardware.usb_of(ttys / p.name / "device") not in whole)


def _connect(device: IO[bytes], interfaces: Sequence[int]) -> str:
    """The kernel asked to give each interface its driver again."""
    size = struct.calcsize("iiP")  # struct usbdevfs_ioctl, the same request on 32 and 64 bit
    request = (3 << 30) | (size << 16) | (0x55 << 8) | 0x12
    for number in interfaces:
        try:
            fcntl.ioctl(device, request, struct.pack("iiP", number, CONNECT, 0))
        except OSError as e:
            if e.errno != errno.EBUSY:
                return f"interface {number}: {errno.errorcode.get(e.errno or 0, str(e.errno))}"
    return ""


def _attach(node: str, interfaces: Sequence[int]) -> str:
    """ "" = done; else why not. An interface a driver already has answers busy: no failure."""
    try:
        with open(node, "wb") as device:
            return _connect(device, interfaces)
    except OSError as e:
        return f"open: {errno.errorcode.get(e.errno or 0, str(e.errno))}"


async def reclaim(devices: Sequence[UsbDevice], done: set[str]) -> bool:
    """A webcam or a headset taken whole by an earlier session comes back without its driver: no camera, no microphone.
    Once per device plugged in (DONE keeps them); never while a FreeRDP holds them. True = the devices are to be read
    again."""
    given = False
    for device in devices:
        if not device.unbound or not device.node or device.node in done:
            continue
        done.add(device.node)  # two of the same model have the same id
        if why := _attach(device.node, device.unbound):
            events.event(f"USB: {device.product} ({device.id}) not given back: {why}")
        else:
            events.event(f"USB: {device.product} ({device.id}) given back to the thin client")
            given = True
    if given:
        await asyncio.sleep(2)  # the drivers take a moment to make the sound card and /dev/video
    return given


async def gather(settings: conf.Layers, reclaimed: set[str]) -> Devices:
    """What this connection gets, after what stays here is usable again."""
    devices = read_usb()
    if await reclaim(devices, reclaimed):
        devices = read_usb()
    mode, named, touched = settings.get("USB_MODE"), listed(settings, "USB_REDIRECT"), touch_ids()
    kept = kept_ids(devices, named, listed(settings, "USB_LOCAL"), touched)
    ids = usb_ids(devices, mode, named, kept)
    return Devices(usb_option(ids, mode, kept), serial_ports(ids), bool(touched), paths.PCSCD.exists())


async def sound() -> str:
    """The speaker and the microphone in use: the defaults of PipeWire, which the session follows."""
    said = []
    for name, kind in (("speaker", "SINK"), ("microphone", "SOURCE")):
        out = await shell.answer("wpctl", "inspect", f"@DEFAULT_AUDIO_{kind}@", seconds=3)
        found = re.search(r'^[ *]*node.description = "(.*)"$', out, re.MULTILINE)
        said.append(f"{name} {found[1] if found else 'none'}")
    return ", ".join(said)
