"""run boot: the device brought to a known state from its settings (openthinrdp-boot.service), beside the screen of the
kiosk: nothing here may be needed before the sign-in form."""

import grp
import re
import socket
import sys
from pathlib import Path

from . import apply, apt, boot_menu, conf, device, disk, events, files, hardware, initramfs, net, paths, shell, steps
from .browser import install as browser
from .install import stick
from .settings import apply as settings_apply
from .settings import pin, save

LISTS = Path("/var/lib/apt/lists")
ENVIRONMENT = Path("/etc/environment")
OLD_SHARE = paths.STATE / "share-from-domain"
FOLDER = r"(\\\\|//)[A-Za-z0-9.-]+[\\/][A-Za-z0-9 ._$\\/-]+"


def tpm_for_the_kiosk() -> None:
    """The FreeRDP of the kiosk uses the key a person has in the TPM. The images have it: for the devices installed
    before; goes when FROM_MIN passes 0.5.0."""
    try:
        members = grp.getgrnam("tss").gr_mem
    except KeyError:
        return
    if paths.KIOSK_USER not in members and shell.succeeds("usermod", "-aG", "tss", paths.KIOSK_USER):
        may = f"the {paths.KIOSK_USER} account may use the TPM (group tss), from the next start of its session"
        events.event(f"sign-in with a PIN or a badge: {may}")


def own_name() -> None:
    """Devices installed from the same image would report over each other in the management folder. First of all: the
    settings of a new device wait for it (otr/kiosk/firststart.py)."""
    if socket.gethostname() != device.UNNAMED:
        return
    address = files.value(net.SYS / hardware.network().main / "address").replace(":", "")
    if not re.fullmatch("[0-9a-f]{12}", address):
        return
    name = f"{device.UNNAMED}-{address[6:]}"
    done, lines = save.save({"HOSTNAME": name}, save.Device())
    why = ""
    if not done:  # another setting is not valid (written by hand, or by the image): the name does not depend on it
        settings_apply.host_name(name, conf.Layers().get("DOMAIN"))
        why = f"; settings not valid, fix them in the settings dialog: {on_one_line(lines)}"
    events.event(f"name of this device: {name} (from its MAC address){why}")


def on_one_line(lines: list[str]) -> str:
    return ";".join(line.removeprefix("- ") for line in lines)


def keep_old_share() -> None:
    """The folder a version before 0.4.3 found in the domain becomes the setting, once; goes when FROM_MIN passes
    0.5.0."""
    folder = files.old(OLD_SHARE).strip()  # not read is not none: it would be removed below
    if folder and re.fullmatch(FOLDER, folder) and not conf.Layers().get("MGMT_SHARE"):
        done, lines = save.save({"MGMT_SHARE": folder}, save.Device())
        if not done:
            why = f"could not be kept as a setting, tried again at the next start: {on_one_line(lines)}"
            events.event(f"management folder {folder} found in the domain {why}")
            return
        events.event(f"management folder {folder} kept as a setting (it was found in the domain)")
    OLD_SHARE.unlink(missing_ok=True)


def nearly_full_disk() -> None:
    """At every start, in the events the manager shows."""
    if why := disk.lacks(0):
        events.event(f"the disk is nearly full ({why}): the updates wait until there is room")


def settings() -> None:
    apply.main([])


def environment() -> None:
    """KRB5_CONFIG=/dev/null of the versions before 0.5.0 (RDP_AUTH=ntlm), which FreeRDP is now told by itself; goes
    when FROM_MIN passes 0.5.0."""
    old = files.old(ENVIRONMENT)
    files.update(ENVIRONMENT, re.sub("^KRB5_CONFIG=/dev/null\n", "", old, flags=re.MULTILINE))


def first_package_lists() -> None:
    """An installation from the ISO has none: later, with the network up."""
    if not any(LISTS.glob("*Release")):
        shell.apart("openthinrdp-apt-lists", paths.HOME / "run", "boot", "lists", options=("--on-active=60",))


def fetch_package_lists() -> int:
    if apt.refresh(now=True):
        events.event("package lists fetched in the background")
        return 0
    events.event("package lists could not be fetched in the background (no mirror?), tried again at the next update")
    return 1


def chosen_browser() -> None:
    """An install that failed, or a device whose image came without the browser of its settings: with the network up."""
    browser.start(conf.Layers(), "--on-active=60")


def start_of_the_disk() -> None:
    """A Raspberry Pi has no GRUB: its image is built with the silent command line, and keeps the initramfs of Debian,
    as the same card starts from any of its boards."""
    if device.GRUB.is_file():
        steps.each("boot", (boot_menu.set_up, initramfs.fit))


def live_stick() -> None:
    """A partition to keep the settings, made at the first start."""
    stick.at_boot(conf.Layers())


STEPS = (
    pin.migrate,  # a hash in the settings files goes to its file of root before anyone reads them
    tpm_for_the_kiosk,
    own_name,
    keep_old_share,
    nearly_full_disk,
    settings,
    environment,
    first_package_lists,
    chosen_browser,
    start_of_the_disk,
    live_stick,
)


def main(arguments: list[str]) -> int:
    if arguments == ["lists"]:
        return fetch_package_lists()
    steps.each("boot", STEPS)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
