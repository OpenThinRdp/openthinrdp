"""The status of the machine: what is plugged into it, its load, its firmware and its next power on."""

import os
import time
from pathlib import Path

from .. import files, hardware, shell
from .about import Facts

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


def monitors(_facts: Facts) -> str:
    return "".join(f"{s}  " for s in hardware.screens()) or "none"


def webcam(_facts: Facts) -> str:
    return hardware.usb_of(hardware.SYS / "class/video4linux/video0") or "none"


def usb(_facts: Facts) -> str:
    return "".join(f"{u}; " for u in hardware.usb())


def peripherals(_facts: Facts) -> str:
    """<kind> <vendor:product> <name>, for the device page of the manager and its notice when a required one is gone."""
    found = ""
    for u in hardware.usb():
        of = next(iter(u.interfaces), "") if u.device_class in ("00", "ef") else u.device_class
        kind = PERIPHERALS.get(of, "other")
        if of == "ff" and not any(u.path.glob("*:1.0/ttyUSB*")):
            kind = "other"
        found += f"{kind} {u.ident} {u.name.replace(';', '')}; "
    return found


def _dell_setting(facts: Facts, name: str) -> str | None:
    """A setting of the BIOS of a Dell (read without its password), None on the others."""
    if facts.model.vendor == "Dell Inc." and not DELL.is_dir():
        shell.succeeds("modprobe", "-q", "dell-wmi-sysman")
    return files.read(DELL / name / "current_value")


def ac_recovery(facts: Facts) -> str | None:
    """What a Dell does when the power comes back: Off = it stays off."""
    return _dell_setting(facts, "AcPwrRcvry")


def deep_sleep(facts: Facts) -> str | None:
    """Deep Sleep Control of a Dell: unless Disabled, the network card and the alarm of the clock can be without power
    once switched off, and neither Wake-on-LAN nor POWER_ON_TIME wakes the device."""
    return _dell_setting(facts, "DeepSleepCtrl")


def temperature(_facts: Facts) -> str:
    zones = (hardware.read(z) for z in (hardware.SYS / "class/thermal").glob("thermal_zone*/temp"))
    return f"{max((int(t) for t in zones if files.digits(t)), default=0) // 1000} C"


def ram(_facts: Facts) -> str:
    kib = hardware.memory()
    return f"{(kib['MemTotal'] - kib['MemAvailable']) // 1024} / {kib['MemTotal'] // 1024} MB"


def cpu_load(_facts: Facts) -> str:
    """The load of the last 5 minutes over the cores (100% = every core busy)."""
    load, cores = hardware.read(hardware.PROC / "loadavg").split()[1], len(os.sched_getaffinity(0))
    return f"{int(float(load) * 100 / cores + 0.5)}% ({load} / {cores})"


def disk_free(_facts: Facts) -> str:
    rows = files.lines(shell.output("df", "-h", "/"))[1:]
    return rows[0].split()[3] if rows else ""


def next_power_on(_facts: Facts) -> str:
    alarm = hardware.read(hardware.SYS / "class/rtc/rtc0/wakealarm")
    return time.strftime("%a %d/%m %H:%M", time.localtime(int(alarm))) if files.digits(alarm) else "none"
