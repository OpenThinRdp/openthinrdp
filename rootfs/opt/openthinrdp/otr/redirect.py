"""What of the thin client goes to Windows: USB devices whole, serial ports, the touch screen. Webcams and sound devices stay here: passed
whole over USB they reach the console session of the virtual machine, not the remote one (no microphone in a call)."""
import asyncio
import errno
import fcntl
import re
import struct
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from . import conf, connect, files, paths
from .events import event

SYS = Path("/sys")
DEV = Path("/dev")
MOUNTS = Path("/proc/self/mountinfo")
ID = re.compile(r"[0-9a-f]{4}:[0-9a-f]{4}")
STORAGE, SOUND, VIDEO, SMARTCARD, HID = "08", "01", "0e", "0b", "03"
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
CONNECT = 0x5517        # USBDEVFS_CONNECT: the kernel attaches its driver again


@dataclass(frozen=True)
class UsbDevice:
    port: str                                   # 1-4.2: where it is plugged in
    id: str                                     # vendor:product
    product: str = ""
    interfaces: tuple[tuple[str, str], ...] = ()    # class, protocol (only for HID)
    network: bool = False                       # an adapter of the device: without it there is no session
    touch: bool = False                         # its touches go through the RDP channel
    system: bool = False                        # the running system is on it
    camera: bool = False                        # the Linux driver holds it: the camera channel can give it
    unbound: tuple[int, ...] = ()               # sound and video interfaces left without their driver
    node: str = ""                              # /dev/bus/usb/BBB/DDD


@dataclass(frozen=True)
class Devices:
    """What one connection gets."""
    usb: str = ""                               # the /usb option of FreeRDP
    held: tuple[str, ...] = ()                  # the ids in it: they wait for the desktop (usb-hold.sh)
    serial: tuple[str, ...] = ()
    touch: bool = False


def _read(path: Path) -> str:
    return (files.read(path) or "").strip()


def _driver(interface: Path) -> str:
    link = interface / "driver"
    return link.resolve().name if link.exists() else ""


def _above(path: Path) -> Path | None:
    """The USB device a sysfs folder belongs to (itself or one above it)."""
    real = path.resolve()
    return next((p for p in (real, *real.parents) if (p / "idVendor").is_file()), None)


def _id(device: Path) -> str:
    return f"{_read(device / 'idVendor')}:{_read(device / 'idProduct')}".lower()


def _system_ids() -> set[str]:
    """The devices that hold the running system (root, boot partition, live medium): a mount outside /media."""
    found = set()
    for line in (files.read(MOUNTS) or "").splitlines():
        words = line.split()
        if len(words) > 4 and not words[4].startswith("/media/") and (device := _above(SYS / "dev/block" / words[2])):
            found.add(_id(device))
    return found


def touch_ids() -> set[str]:
    """Touch screens: the ones udev noted when they appeared, and the input devices the kernel marks as direct."""
    found = set((files.read(paths.STATE / "touch-usb") or "").lower().split())
    for entry in SYS.glob("class/input/input*"):
        properties = _read(entry / "properties")
        if re.fullmatch("[0-9a-fA-F]+", properties) and int(properties, 16) & 2 and (device := _above(entry / "device")):
            found.add(_id(device))
    return {i for i in found if ID.fullmatch(i)}


def _device(folder: Path, *, network: bool, touch: bool, system: bool) -> UsbDevice:
    interfaces, unbound, camera = [], [], False
    for entry in sorted(folder.glob("*:*")):
        if not (kind := _read(entry / "bInterfaceClass")):
            continue
        interfaces.append((kind, _read(entry / "bInterfaceProtocol") if kind == HID else ""))
        if kind in (SOUND, VIDEO):
            driver = _driver(entry)
            camera = camera or (kind == VIDEO and driver == "uvcvideo")
            if driver in ("", "usbfs"):
                unbound.append(int(_read(entry / "bInterfaceNumber") or "0", 16))
    bus, number = _read(folder / "busnum"), _read(folder / "devnum")
    node = str(DEV / "bus/usb" / f"{int(bus):03}" / f"{int(number):03}") if bus.isdigit() and number.isdigit() else ""
    return UsbDevice(folder.name, _id(folder), _read(folder / "product"), tuple(interfaces), network, touch, system, camera,
                     tuple(unbound), node)


def read_usb() -> list[UsbDevice]:
    """The USB devices plugged in now, hubs aside."""
    adapters = {_above(a) for a in SYS.glob("class/net/*/device")}
    touch, system = touch_ids(), _system_ids()
    return [_device(d, network=d.resolve() in adapters, touch=_id(d) in touch, system=_id(d) in system)
            for d in sorted(SYS.glob("bus/usb/devices/[0-9]*-*"))
            if ":" not in d.name and (d / "idVendor").is_file() and _read(d / "bDeviceClass") != "09"]


def goes_whole(device: UsbDevice, *, auto: bool) -> bool:
    """With no list: every device but those that are of use here. AUTO: a device that is only storage stays, as a drive."""
    storage_only = {kind for kind, _ in device.interfaces} == {STORAGE}
    # "Hub Controller": the service chip of the hubs in some monitors, a driver error in Windows
    return (not any(i in STAYS for i in device.interfaces) and not device.network and not device.touch
            and device.product != "Hub Controller" and not (auto and storage_only))


def usb_ids(devices: Sequence[UsbDevice], mode: str, listed: set[str], local: set[str]) -> list[str]:
    """The ids FreeRDP is given. LISTED = USB_REDIRECT, LOCAL = USB_LOCAL (stays here in every mode)."""
    ruled = {d.id for d in devices if mode not in ("disks", "list") and goes_whole(d, auto=mode == "auto")}
    # readers and the disk of the system never go, even when listed
    never = {d.id for d in devices if d.system or (SMARTCARD, "") in d.interfaces} | local
    return sorted(i for i in (listed | ruled) - never if ID.fullmatch(i))


def usb_option(ids: Sequence[str], mode: str) -> str:
    """"list": those and no other, also when plugged in later. Else every device, also plugged in later, by FreeRDP's filter (the classes
    of STAYS; storage too with disks and auto, which mount it here); a device that restarts in another mode is passed again."""
    listed = "#".join(ids)
    if mode == "list":
        return f"/usb:id:{listed}" if listed else ""
    kept = "#08" if mode in ("disks", "auto") else ""
    return f"/usb:auto{',id:' + listed if listed else ''},filter:03#09#0b#e0#01#0e{kept}"


def serial_ports() -> tuple[str, ...]:
    return tuple(str(p) for pattern in ("ttyUSB*", "ttyACM*", "ttyS0") for p in sorted(DEV.glob(pattern)))


def webcams() -> str:
    """The cameras the camera channel can give now, "port id" each."""
    return " ".join(f"{d.port} {d.id}" for d in read_usb() if d.camera)


def _attach(node: str, interfaces: Sequence[int]) -> str:
    """"" = done; else why not. An interface a driver already has answers busy: no failure."""
    size = struct.calcsize("iiP")               # struct usbdevfs_ioctl, the same request on 32 and 64 bit
    request = (3 << 30) | (size << 16) | (0x55 << 8) | 0x12
    try:
        with open(node, "wb") as device:
            for number in interfaces:
                try:
                    fcntl.ioctl(device, request, struct.pack("iiP", number, CONNECT, 0))
                except OSError as e:
                    if e.errno != errno.EBUSY:
                        return f"interface {number}: {errno.errorcode.get(e.errno or 0, str(e.errno))}"
    except OSError as e:
        return f"open: {errno.errorcode.get(e.errno or 0, str(e.errno))}"
    return ""


async def reclaim(devices: Sequence[UsbDevice], done: set[str]) -> bool:
    """A webcam or a headset taken whole by an earlier session comes back without its driver: no camera, no microphone. Once per device
    (DONE keeps them); never while a FreeRDP holds them. True = the devices are to be read again."""
    given = False
    for device in devices:
        if not device.unbound or not device.node or device.id in done:
            continue
        done.add(device.id)
        if why := _attach(device.node, device.unbound):
            event(f"USB: {device.product} ({device.id}) not given back: {why}")
        else:
            event(f"USB: {device.product} ({device.id}) given back to the thin client")
            given = True
    if given:
        await asyncio.sleep(2)          # the drivers take a moment to make the sound card and /dev/video
    return given


async def gather(settings: conf.Layers, reclaimed: set[str]) -> Devices:
    """What this connection gets, after what stays here is usable again."""
    devices = read_usb()
    if await reclaim(devices, reclaimed):
        devices = read_usb()
    mode = settings.get("USB_MODE")
    ids = usb_ids(devices, mode, set(settings.get("USB_REDIRECT").lower().split()), set(settings.get("USB_LOCAL").lower().split()))
    option = usb_option(ids, mode)
    return Devices(option, tuple(ids) if option else (), serial_ports(), bool(touch_ids()))


async def sound() -> str:
    """The speaker and the microphone in use: the defaults of PipeWire, which the session follows."""
    said = []
    for name, kind in (("speaker", "SINK"), ("microphone", "SOURCE")):
        out = await connect.output("wpctl", "inspect", f"@DEFAULT_AUDIO_{kind}@", seconds=3)
        found = re.search(r'^[ *]*node.description = "(.*)"$', out, re.MULTILINE)
        said.append(f"{name} {found[1] if found else 'none'}")
    return ", ".join(said)
