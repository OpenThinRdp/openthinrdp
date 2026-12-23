"""What the computer is made of, from /sys and /proc: one reading for the report, the hardware test and the anonymous data."""
import re
from dataclasses import dataclass
from pathlib import Path

from . import shell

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
    found = re.search(r"^model name\s*: (.*)$", "\n".join((PROC / "cpuinfo").read_text(errors="replace").splitlines()), re.MULTILINE)
    return found[1] if found else ""


def memory() -> dict[str, int]:
    """/proc/meminfo, in KiB."""
    lines = (PROC / "meminfo").read_text().splitlines()
    return {key: int(value.split()[0]) for key, _, value in (line.partition(":") for line in lines)}


def live() -> bool:
    return "boot=live" in read(PROC / "cmdline").split()


def secure_boot() -> bool:
    try:
        return (SYS / SECURE_BOOT).read_bytes()[-1:] == b"\x01"
    except OSError:
        return False


@dataclass(frozen=True)
class Screen:
    name: str
    mode: str               # the one it prefers: "1920x1080"


def screens() -> list[Screen]:
    """The screens connected."""
    return [Screen(c.name.partition("-")[2], read(c / "modes"))
            for c in sorted((SYS / "class/drm").glob("card*-*")) if read(c / "status") == "connected"]


@dataclass(frozen=True)
class Usb:
    path: Path
    ident: str                      # vendor:product
    name: str
    device_class: str
    interfaces: tuple[str, ...]     # their classes, the first interface first


def usb() -> list[Usb]:
    """The USB devices plugged in, hubs left out."""
    found = []
    for d in sorted((SYS / "bus/usb/devices").glob("[0-9]*-[0-9]*")):
        if (d / "idVendor").is_file() and (of_device := read(d / "bDeviceClass")) != "09":
            interfaces = tuple(read(i / "bInterfaceClass") for i in sorted(d.glob("*:*")))
            found.append(Usb(d, usb_id(d), read(d / "product"), of_device, interfaces))
    return found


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
    kind: str               # the class and subclass: "0280" = Wi-Fi
    ident: str              # vendor:device
    driver: str


def pci() -> list[Pci]:
    found = []
    for d in sorted((SYS / "bus/pci/devices").glob("*")):
        if kind := read(d / "class"):
            ident = f"{read(d / 'vendor')}:{read(d / 'device')}".replace("0x", "")
            found.append(Pci(kind[2:6], ident, driver(d)))
    return found


def driver(device: Path) -> str:
    link = device / "driver"
    return link.resolve().name if link.exists() else ""


@dataclass(frozen=True)
class Network:
    """The adapters. Wired: built in (enp...) and on USB (enx...). Wi-Fi: wl..."""
    wired: list[str]
    wifi: list[str]

    def attribute(self, nic: str, name: str) -> str:
        return read(SYS / "class/net" / nic / name)

    def driver(self, nic: str) -> str:
        return driver(SYS / "class/net" / nic / "device")

    @property
    def main(self) -> str:
        """The first wired one with the cable in; without cable the Wi-Fi with an address; else the first wired one."""
        cabled = (n for n in self.wired if self.attribute(n, "carrier") == "1")
        connected = (n for n in self.wifi if shell.output("ip", "-4", "-o", "addr", "show", "dev", n).find("inet") >= 0)
        return next(cabled, "") or next(connected, "") or next(iter(self.wired + self.wifi), "")


def network() -> Network:
    names = sorted(p.name for p in (SYS / "class/net").glob("*"))
    return Network([n for n in names if n.startswith(("en", "eth"))], [n for n in names if n.startswith("wl")])


def address(nic: str) -> str:
    """The first global IPv4 address of an adapter with its prefix."""
    words = shell.output("ip", "-4", "-o", "addr", "show", "dev", nic, "scope", "global").split() if nic else []
    return words[3] if len(words) > 3 else ""


def route() -> tuple[str, str]:
    """The gateway and the adapter of the default route."""
    words = shell.output("ip", "-4", "route", "show", "default").partition("\n")[0].split()
    after = dict(zip(words, words[1:]))
    return after.get("via", ""), after.get("dev", "")
