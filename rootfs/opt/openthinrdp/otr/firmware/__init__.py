"""The firmware of the hardware this device has, and no more: the packages firmware-* of Debian, nothing else.

The ISO carries them all, 1.1 GB unpacked, so that the live system runs on any PC; on a 4 GB flash disk they left no
room for the updates. Their files are in a squashfs of their own there (image/iso/inside.sh), which the installer does
not copy: at the end of the installation from_stick.py takes the ones of this hardware out of it. From then on
missing.py gets from the Debian mirror what hardware added later asks for."""

from .. import apt

# On every device: the adapters on USB (Realtek, MediaTek, the old Atheros sticks), as one plugged in later needs its
# firmware to reach the network that would bring it, and the serial adapters and card readers of misc-nonfree
ALWAYS = {
    "firmware-ath9k-htc",
    "firmware-carl9170",
    "firmware-linux-free",
    "firmware-mediatek",
    "firmware-misc-nonfree",
    "firmware-realtek",
}


def installed() -> set[str]:
    """Without the "installers" of b43: they are no firmware, they download it."""
    return {name for name in apt.installed("firmware-*") if not name.endswith("-installer")}
