"""Broadcom's own Wi-Fi driver (wl, the package broadcom-sta-dkms) for the cards no free driver runs: the BCM4311, 4312,
4321, 4322, 4331, 4352 and 4360 of many laptops of the Windows 7 years. Their free driver, b43, needs a firmware Debian
may not ship. The module is built when the image is (build.py), and again on a device with such a card for each kernel
of Debian's updates; card.py gives it the card at the start."""

from .. import paths

CARD = paths.STATE / "wl-card"  # the card that was given to it, by its PCI address: this device needs the module
