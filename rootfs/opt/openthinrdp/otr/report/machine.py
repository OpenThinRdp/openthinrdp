"""The status of the machine: what is plugged into it, its load, its firmware and its next power on."""

import os
import time
from pathlib import Path

from .. import files, hardware, shell
from .about import Device

DELL = Path("/sys/class/firmware-attributes/dell-wmi-sysman/attributes")

# the class of a USB device or of its first interface, by the kind of peripheral the manager shows
PERIPHERALS = {
    "07": "printer",
    "0e": "camera",
    "01": "audio",
    "08": "storage",
    "0b": "smartcard",
    "02": "serial",
    "0a": "serial",
    "03": "input",
    "e0": "wireless",
    "ff": "serial",
}


def monitors(_d: Device) -> str:
    return "".join(f"{s.name} {s.mode}  " for s in hardware.screens()) or "none"


def webcam(_d: Device) -> str:
    return hardware.usb_of(hardware.SYS / "class/video4linux/video0") or "none"


def usb(_d: Device) -> str:
    return "".join(f"{u.ident} {u.name}; " for u in hardware.usb())


def peripherals(_d: Device) -> str:
    """<kind> <vendor:product> <name>, for the device page of the manager and its notice when a required one is gone."""
    found = ""
    for u in hardware.usb():
        of = next(iter(u.interfaces), "") if u.device_class in ("00", "ef") else u.device_class
        kind = PERIPHERALS.get(of, "other")
        if of == "ff" and not any(u.path.glob("*:1.0/ttyUSB*")):
            kind = "other"
        found += f"{kind} {u.ident} {u.name.replace(';', '')}; "
    return found


def ac_recovery(d: Device) -> str | None:
    """What a Dell does when the power comes back (read without the BIOS password): Off = it stays off."""
    if d.model.vendor == "Dell Inc." and not DELL.is_dir():
        shell.succeeds("modprobe", "-q", "dell-wmi-sysman")
    return files.read(DELL / "AcPwrRcvry/current_value")


def temperature(_d: Device) -> str:
    zones = (hardware.read(z) for z in (hardware.SYS / "class/thermal").glob("thermal_zone*/temp"))
    return f"{max((int(t) for t in zones if t.isdigit()), default=0) // 1000} C"


def ram(_d: Device) -> str:
    kib = hardware.memory()
    return f"{(kib['MemTotal'] - kib['MemAvailable']) // 1024} / {kib['MemTotal'] // 1024} MB"


def cpu_load(_d: Device) -> str:
    """The load of the last 5 minutes over the cores (100% = every core busy)."""
    load, cores = hardware.read(hardware.PROC / "loadavg").split()[1], len(os.sched_getaffinity(0))
    return f"{int(float(load) * 100 / cores + 0.5)}% ({load} / {cores})"


def disk_free(_d: Device) -> str:
    rows = shell.output("df", "-h", "/").splitlines()[1:]
    return rows[0].split()[3] if rows else ""


def next_power_on(_d: Device) -> str:
    alarm = hardware.read(hardware.SYS / "class/rtc/rtc0/wakealarm")
    return time.strftime("%a %d/%m %H:%M", time.localtime(int(alarm))) if alarm.isdigit() else "none"
