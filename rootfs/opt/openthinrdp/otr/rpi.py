"""run rpi repository|boot: a Raspberry Pi runs the kernel of Raspberry Pi (docs/arm.md). Its driver of the screen
(vc4) has a correction Debian's lacks (#61). From their archive come the kernel and the boot firmware only
(rpi/raspberrypi.pref), signed with their key.

    repository   their archive, its key and what may come from it, in /etc (image/rpi/customize.sh)
    boot         kernels, initramfs and device trees on the firmware partition, with config.txt and cmdline.txt

A device with Debian's kernel moves with an update (switch, otr/updates/packages.py)."""

import contextlib
import sys
from collections.abc import Iterator
from pathlib import Path

from . import apt, files, shell

PACKAGES = ("linux-image-rpi-v8", "linux-image-rpi-2712", "raspi-firmware")  # Pi 4, Pi 5 (image/packages.list)
DATA = Path(__file__).resolve().parents[1] / "rpi"  # of this program: during an update, that of the package
ETC, BOOT, FIRMWARE = Path("/etc"), Path("/boot"), Path("/boot/firmware")
KEYRING = Path("/usr/share/keyrings/openthinrdp-raspberrypi.asc")  # as in rpi/raspberrypi.list
# what raspi-firmware of Debian read: Raspberry Pi's takes its defaults
OBSOLETE = ("raspi-firmware", "raspi-firmware.dpkg-dist", "raspi-extra-cmdline", "raspi-firmware-custom")
# for the two boot hooks alone: the postinst of a kernel reads the file too, and would make no initramfs
HOLD = "\ncase $0 in */z50-raspi-firmware) exit 0 ;; esac # held by OpenThinRDP\n"


def repository() -> None:
    for name, place in (
        ("raspberrypi-archive.asc", KEYRING),
        ("raspberrypi.list", ETC / "apt/sources.list.d/openthinrdp-raspberrypi.list"),
        ("raspberrypi.pref", ETC / "apt/preferences.d/openthinrdp-raspberrypi"),
        ("53openthinrdp-raspberrypi", ETC / "apt/apt.conf.d/53openthinrdp-raspberrypi"),
    ):
        place.parent.mkdir(parents=True, exist_ok=True)
        files.write(place, (DATA / name).read_bytes())


def _hook(folder: str, version: str, image: Path) -> None:
    hook = ETC / folder / "z50-raspi-firmware"
    done = shell.run(hook, version, image, env={"DEB_MAINT_PARAMS": "configure"}, merged=True)
    if done.returncode:
        raise OSError(f"{hook} {version}: {done.stdout.strip()[-200:]}")


def boot() -> None:
    """What the firmware of the Pi reads. config.txt, written last, names no kernel: until then a device that had
    Debian's starts as before."""
    for image in sorted(BOOT.glob("vmlinuz-*+rpt-rpi-*")):
        version = image.name.removeprefix("vmlinuz-")
        _hook("kernel/postinst.d", version, image)
        _hook("initramfs/post-update.d", version, BOOT / f"initrd.img-{version}")
    if missing := [name for name in ("kernel8.img", "initramfs8") if not (FIRMWARE / name).is_file()]:
        raise OSError(f"not on the firmware partition: {' '.join(missing)}")
    # two kernels: an update of the initramfs (the splash of a site) is for both
    updates = ETC / "initramfs-tools/update-initramfs.conf"
    files.write(updates, files.old(updates).replace("update_initramfs=yes", "update_initramfs=all"))
    quiet = (DATA.parent / "quiet-boot").read_text(encoding="utf-8").strip()
    cmdline = (DATA / "cmdline.txt").read_text(encoding="utf-8").strip()
    files.write(FIRMWARE / "cmdline.txt", f"{cmdline} {quiet}\n")
    files.write(FIRMWARE / "config.txt", (DATA / "config.txt").read_bytes())


def due() -> bool:
    """The firmware partition still starts Debian's kernel: raspi-firmware of Debian wrote its config.txt."""
    return "upstream_kernel=1" in files.old(FIRMWARE / "config.txt")


@contextlib.contextmanager
def _held() -> Iterator[None]:
    """No hook of raspi-firmware (Debian's and Raspberry Pi's both read this file) touches the firmware partition: the
    device starts as before until all is there. After an error the hooks are as before; after a power cut they stay
    held until the next try, which ends it."""
    settings = ETC / "default/raspi-firmware"
    before = files.old(settings).removesuffix(HOLD)
    files.write(settings, before + HOLD)
    try:
        yield
    except BaseException:
        files.write(settings, before)
        raise


def switch() -> None:
    """From Debian's kernel to Raspberry Pi's. Refused or OSError: the device starts as before, tried again. Debian's
    stays on the disk until the device has started with the new one (drop_debian)."""
    repository()
    if not apt.refresh(now=True):
        raise apt.Refused("the package lists could not be fetched")
    with _held():
        # (the settings of Debian's package, changed by the image, are not asked about: they go below)
        apt.add(*PACKAGES, options=("-o", "Dpkg::Options::=--force-confold"))
    for name in OBSOLETE:
        (ETC / "default" / name).unlink(missing_ok=True)
    boot()


def drop_debian(running: str) -> None:
    """A device that moved and has started with the kernel RUNNING, one of Raspberry Pi: Debian's goes."""
    if "+rpt-" not in running:
        return
    apt.remove("linux-image-arm64", *apt.installed("linux-image-*+deb*"))
    for pattern in ("vmlinuz-*", "initrd.img-*"):
        for file in FIRMWARE.glob(pattern):
            file.unlink()


def main(arguments: list[str]) -> int:
    match arguments:
        case ["repository"]:
            repository()
        case ["boot"]:
            boot()
        case _:
            print("usage: run rpi repository | boot", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
