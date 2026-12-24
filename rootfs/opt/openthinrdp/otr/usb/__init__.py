"""The USB storage plugged in: used here, as a drive of the session, or whole by Windows (otr/redirect.py)."""

from .. import conf, files, hardware

STORAGE, SMARTCARD = "08", "0b"  # classes of USB interfaces
MEDIA = "/media/"  # where it is mounted


def _listed(settings: conf.Layers, key: str) -> list[str]:
    return settings.get(key).lower().split()


def redirected(ident: str, settings: conf.Layers) -> bool:
    """Named by the site to go to Windows whole (USB_REDIRECT); USB_LOCAL keeps it here in every case."""
    return ident in _listed(settings, "USB_REDIRECT") and ident not in _listed(settings, "USB_LOCAL")


def stays(device: hardware.Usb | None, settings: conf.Layers) -> bool:
    """The storage of DEVICE is a drive here. With USB_MODE=auto when it is storage and nothing else: an instrument with
    a stick inside works only with its Windows driver; a smart card reader never goes whole, so its storage stays."""
    mode = settings.get("USB_MODE")
    if device is None:
        return mode == "disks"
    if device.ident in _listed(settings, "USB_LOCAL"):
        return True
    if redirected(device.ident, settings):
        return False
    only_storage = set(device.interfaces) == {STORAGE}
    return mode == "disks" or mode == "auto" and (only_storage or SMARTCARD in device.interfaces)


def device_of(block: str) -> hardware.Usb | None:
    """The USB device a disk or a partition ("sda1") is on."""
    folder = hardware.usb_above(hardware.SYS / "class/block" / block)
    return hardware.usb_device(folder) if folder else None


def mounted() -> list[tuple[str, str]]:
    """The storage mounted here: the name of its partition, its folder."""
    pairs = (line.split()[:2] for line in (files.read(hardware.PROC / "mounts") or "").splitlines())
    return [(node.removeprefix("/dev/"), where) for node, where in pairs if where.startswith(MEDIA)]
