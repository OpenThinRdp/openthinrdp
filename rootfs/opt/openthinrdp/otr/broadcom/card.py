"""run broadcom.card: at the start, before the network. wl is on the blacklist of modprobe: by itself it would take the
cards the free brcmsmac and brcmfmac run well. So it gets a card only once those had their turn and made no interface.
It is not signed: with Secure Boot on the kernel refuses it."""

import os
from fnmatch import fnmatchcase

from .. import events, files, hardware, paths, shell
from . import CARD

REFUSED = paths.RUN / "openthinrdp-wl-secureboot"  # the first start tells to switch Secure Boot off
VENDOR = "14e4:"
FREE = ("b43", "b43legacy", "brcmsmac", "bcma", "ssb")


def waiting(cards: list[hardware.Pci], known: list[str]) -> hardware.Pci | None:
    """The card without an interface that wl knows, by the aliases of its module."""
    for card in cards:
        name = hardware.read(card.path / "modalias").lower()
        if name and not card.has_network() and any(fnmatchcase(name, alias.lower()) for alias in known):
            return card
    return None


def give(card: str) -> None:
    files.write(CARD, f"{card}\n")
    loaded = [driver for driver in FREE if (hardware.SYS / "module" / driver).is_dir()]
    shell.succeeds("modprobe", "-r", *FREE)
    if shell.succeeds("modprobe", "wl"):
        events.event(f"Wi-Fi: Broadcom card {card} given to Broadcom's driver (wl)")
        return
    if hardware.secure_boot():
        REFUSED.touch()
        events.event(f"Wi-Fi: Broadcom card {card} needs Broadcom's driver (wl), refused with Secure Boot on")
    else:
        events.event(f"Wi-Fi: Broadcom card {card}, Broadcom's driver (wl) did not load")
    for driver in loaded:  # they keep the other Broadcom cards
        shell.succeeds("modprobe", driver)


def main() -> None:
    cards = [card for card in hardware.wifi_cards() if card.ident.startswith(VENDOR)]
    if not cards:  # most PCs: no wait for udev
        CARD.unlink(missing_ok=True)
        return
    known = files.lines(shell.output("modinfo", "-F", "alias", "wl"))
    if not known:
        if card := files.value(CARD):
            why = f"needs Broadcom's driver (wl), not built for the kernel {os.uname().release} yet"
            when = "it is built after the next Debian updates, with a network (a cable)"
            events.event(f"Wi-Fi: Broadcom card {card} {why}: {when}")
        return
    shell.succeeds("udevadm", "settle", "-t", "20")
    if card := waiting(cards, known):
        give(card.path.name)
    elif not (hardware.SYS / "module/wl").is_dir():
        CARD.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
