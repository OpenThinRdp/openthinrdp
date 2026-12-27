"""What the computer is made of, from /sys and /proc: one reading for the report, the hardware test and the anonymous
data."""

import itertools
import re
from dataclasses import dataclass
from pathlib import Path

from . import files, net, shell

SYS = Path("/sys")
PROC = Path("/proc")
SECURE_BOOT = "firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"


def read(path: Path) -> str:
    """The first line of a file of the kernel, "" when there is none."""
    try:
        text = path.read_bytes().decode("utf-8", "replace")
    except OSError:
        return ""
    return text.replace("\0", "").partition("\n")[0].rstrip()


@dataclass(frozen=True)
class Model:
    vendor: str
    product: str
    version: str
    serial: str
    bios_version: str
    bios_date: str


def model() -> Model:
    names = ("sys_vendor", "product_name", "product_version", "product_serial", "bios_version", "bios_date")
    return Model(*(read(SYS / "class/dmi/id" / name) for name in names))


def processor() -> str:
    found = re.search(r"^model name\s*: (.*)$", (PROC / "cpuinfo").read_text(errors="replace"), re.MULTILINE)
    return found[1] if found else ""


def memory() -> dict[str, int]:
    """/proc/meminfo, in KiB."""
    lines = files.lines((PROC / "meminfo").read_text())
    return {key: int(value.split()[0]) for key, _, value in (line.partition(":") for line in lines)}


def live() -> bool:
    return "boot=live" in read(PROC / "cmdline").split()


def uefi() -> bool:
    return (SYS / "firmware/efi").is_dir()


def tpm() -> bool:
    return Path("/dev/tpmrm0").exists() or Path("/dev/tpm0").exists()


def secure_boot() -> bool:
    try:
        return (SYS / SECURE_BOOT).read_bytes()[-1:] == b"\x01"
    except OSError:
        return False


@dataclass(frozen=True)
class Screen:
    name: str
    mode: str  # the one it prefers: "1920x1080"

    def __str__(self) -> str:
        return f"{self.name} {self.mode}"


def screens() -> list[Screen]:
    """The screens connected."""
    return [
        Screen(c.name.partition("-")[2], read(c / "modes"))
        for c in sorted((SYS / "class/drm").glob("card*-*"))
        if read(c / "status") == "connected"
    ]


@dataclass(frozen=True)
class Usb:
    path: Path
    ident: str  # vendor:product
    name: str
    device_class: str
    interfaces: tuple[str, ...]  # their classes, the first interface first

    def __str__(self) -> str:
        return f"{self.ident} {self.name}"


def usb_device(folder: Path) -> Usb:
    interfaces = tuple(read(i / "bInterfaceClass") for i in sorted(folder.glob("*:*")))
    return Usb(folder, usb_id(folder), read(folder / "product"), read(folder / "bDeviceClass"), interfaces)


def usb() -> list[Usb]:
    """The USB devices plugged in, hubs left out."""
    folders = sorted((SYS / "bus/usb/devices").glob("[0-9]*-[0-9]*"))
    devices = (usb_device(folder) for folder in folders if (folder / "idVendor").is_file())
    return [device for device in devices if device.device_class != "09"]


def usb_id(device: Path) -> str:
    return f"{read(device / 'idVendor')}:{read(device / 'idProduct')}".lower()


def usb_above(node: Path) -> Path | None:
    """The USB device a folder of sysfs belongs to: itself or one above it."""
    real = node.resolve()
    return next((p for p in (real, *real.parents) if (p / "idVendor").is_file()), None)


def usb_of(node: Path) -> str:
    """vendor:product of the USB device a device of sysfs is on (a webcam), or nothing."""
    device = usb_above(node)
    return usb_id(device) if device else ""


@dataclass(frozen=True)
class Pci:
    kind: str  # the class and subclass: "0280" = Wi-Fi
    ident: str  # vendor:device
    driver: str
    path: Path

    def has_network(self) -> bool:
        """An interface of its own, or of the bus core under it (b43 on bcma). One held by a driver that cannot run it
        (its firmware missing) has none."""
        return any(self.path.glob("net/*")) or any(self.path.glob("*/net/*"))


def pci() -> list[Pci]:
    found = []
    for d in sorted((SYS / "bus/pci/devices").glob("*")):
        if kind := read(d / "class"):
            ident = f"{read(d / 'vendor')}:{read(d / 'device')}".replace("0x", "")
            found.append(Pci(kind[2:6], ident, driver(d), d))
    return found


def wifi_cards() -> list[Pci]:
    """Those on PCI: nothing tells what a USB stick without a driver is."""
    return [card for card in pci() if card.kind == "0280"]


def driver(device: Path) -> str:
    link = device / "driver"
    return link.resolve().name if link.exists() else ""


@dataclass(frozen=True)
class Network:
    """The adapters. Wired: built in (enp...) and on USB (enx...). Wi-Fi: wl..."""

    wired: list[str]
    wifi: list[str]

    def attribute(self, nic: str, name: str) -> str:
        return read(net.SYS / nic / name)

    def driver(self, nic: str) -> str:
        return driver(net.SYS / nic / "device")

    @property
    def main(self) -> str:
        """The first wired one with the cable in; without cable the Wi-Fi with an address; else the first wired one."""
        cabled = (n for n in self.wired if net.carrier(n))
        connected = (n for n in self.wifi if net.address(n))
        return next(cabled, "") or next(connected, "") or next(iter(self.wired + self.wifi), "")


def network() -> Network:
    return Network(net.wired(), net.wireless())


def route() -> tuple[str, str]:
    """The gateway and the adapter of the default route."""
    words = shell.output("ip", "-4", "route", "show", "default").partition("\n")[0].split()
    after = dict(itertools.pairwise(words))
    return after.get("via", ""), after.get("dev", "")
