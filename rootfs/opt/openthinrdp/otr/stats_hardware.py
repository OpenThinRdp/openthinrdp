"""What the statistics read of the machine and of its installation."""

import re
from pathlib import Path

from . import files, hardware
from .stats_log import Item

USB_KINDS = {"0e": "camera", "0b": "smart-card", "01": "audio", "08": "storage", "07": "printer"}

# the start of a PCI class -> what it is (the Wi-Fi before the other network cards)
PCI_KINDS = (("0280", "wifi"), ("02", "net"), ("03", "gpu"), ("0401", "audio"), ("0403", "audio"))


def yes(truth: object) -> str:
    return "yes" if truth else "no"


def plugged() -> list[tuple[str, object]]:
    """The kinds of USB devices plugged now, never which device."""
    classes = sorted({c for u in hardware.usb() for c in u.interfaces})
    return [("usb", USB_KINDS[c]) for c in classes if c in USB_KINDS]


def installation() -> list[tuple[str, object]]:
    """A live stick: whether it keeps its settings. An installed system: whether Windows is beside it."""
    if not hardware.live():
        windows = "Windows Boot Manager" in (files.read(Path("/boot/grub/grub.cfg")) or "")
        return [("alongside_windows", yes(windows))]
    # why a stick keeps nothing (persist.sh): on, made, off, no-room, not-a-live-stick
    why = re.sub("[^a-z ]", "", hardware.read(Path("/run/openthinrdp-persist")))[:20].replace(" ", "-")
    saved = any(Path("/run/live/persistence").glob("*"))
    return [("live_saved_settings", yes(saved)), ("live_persistence", why)]


def test_results(report: str) -> list[Item]:
    items: list[Item] = []
    for level, name in re.findall(r"^- `(WARN|FAIL)` \*\*([^*]+)\*\*", report, re.MULTILINE):
        if key := re.sub("[^a-z0-9_]", "", name.lower().replace(" ", "_"))[:40]:
            items.append(("otr_hardware", f"t_{key}", level))
    return items


def controllers() -> list[Item]:
    found = []
    for device in hardware.pci():
        if kind := next((kind for start, kind in PCI_KINDS if device.kind.startswith(start)), ""):
            found.append((kind, f"{device.ident} {device.driver or 'none'}"))
    return [("otr_hardware", f"pci_{kind}_{n}", value) for n, (kind, value) in enumerate(found, 1)]
