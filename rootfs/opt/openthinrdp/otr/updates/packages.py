"""The packages of Debian of a version of OpenThinRDP: those its image has, those it no longer has, and the .deb files
that come with it (FreeRDP and the others built here).

    run updates.packages listed|carried   for install.sh, in the folder of the package of an update. carried: 1 when
                                          nothing of the update may follow, the last line says why
    run updates.packages freerdp          1 when the FreeRDP installed is not one of this version: an image without it
                                          is not built

An update also carries, in offline-debs/ARCHITECTURE, the .deb files of Debian a device of an earlier release may lack
(image/offline-debs): they are taken from there, and a mirror is asked only when that is not enough. An update from a
management folder needs no Internet."""

import shutil
import sys
import time
from collections.abc import Callable, Iterable
from functools import partial
from pathlib import Path

from .. import apt, device, events, files, hardware, paths, rpi, shell
from . import work

# 0.4.5: fuse3, unused; plymouth-themes, eight themes nobody sees; hsetroot, whose background the kiosk draws
GONE = ("fuse3", "plymouth-themes", "hsetroot")
# 0.5.0: the kiosk draws and manages its own windows. The one of before still needs them until its last session is over
GONE_WITH_THE_OLD_KIOSK = ("yad", "xprintidle", "xdotool", "openbox")
OLD_KIOSK = paths.HOME / "kiosk.sh"
OLD_NETWORK = Path("/usr/sbin/ifup")
KEPT_FOR_THE_NETWORK = paths.STATE / "offline-debs-network"
SECURE_BOOT = ("shim-signed", "grub-efi-amd64-signed")
TPM = "tpm2-openssl"  # its provider: PIN and badge sign-in
# the first FreeRDP of ours with all this version asks of it (/close-key, the events with the status of the broker,
# /usb:delay, webcams while open):
# base and commit time of image/freerdp, to be raised when the program comes to need a later commit
FREERDP_NEEDED = "3.35.0~udp.202612271410"


def _log(text: str) -> None:
    print(time.strftime("%H:%M:%S"), text, flush=True)


def _miss(names: Iterable[str], why: object) -> None:
    """Written down: the update says DEGRADED in its status, and the next checks try again (updates/check.py)."""
    missing = " ".join(names)
    _log(f"WARNING: not installed, {why}: {missing}")
    files.write(work.MISSING, f"{files.old(work.MISSING).strip()} {missing}".strip() + "\n")
    events.event(f"software update: packages missing, the device runs without them: {missing}")


def _brought(package: Path) -> Path:
    """The .deb files of Debian that PACKAGE carries for this device."""
    return package / "offline-debs" / device.architecture()


def _try(package: Path, step: Callable[[], object]) -> None:
    apt.offline_first(_brought(package), step)


def _ours() -> Path:
    """The .deb files of ours that could not be installed: tried again from there."""
    return work.DIR / "waiting"


def retry_missing() -> None:
    """The packages the last update could not install, again at most once an hour. Debian has one of the name of ours
    without our change (PIN and badge need it): that one is never installed in its place."""
    missing, tried = files.value(work.MISSING).split(), work.DIR / "packages-retry"
    if not missing or files.younger(tried, 3600):
        return
    tried.touch()
    apt.finish()
    apt.refresh()
    ours = sorted(_ours().glob("*.deb"))
    left = [] if ours else [name for name in missing if name == TPM]
    wanted = [name for name in missing if name not in (TPM, *rpi.PACKAGES)] + ours
    if not wanted and not rpi.due():
        return
    try:
        if wanted:
            apt.add(*wanted)
        if rpi.due():
            rpi.switch()
    except (apt.Refused, OSError):
        return
    if left:
        files.write(work.MISSING, f"{' '.join(left)}\n")
    else:
        work.MISSING.unlink(missing_ok=True)
    shutil.rmtree(_ours(), ignore_errors=True)
    names = " ".join(name for name in missing if name not in left)
    events.event(f"software update: the packages that were missing are installed now: {names}")


def _wanted(package: Path) -> list[str]:
    """Those of the image that this device is to have. Not the Secure Boot chain on a PC started with a legacy BIOS:
    its installation removed it."""
    if not (architecture := device.architecture()):  # no list would be found: "done" without a package
        raise OSError("dpkg did not say the architecture")
    listed = files.old(package / f"packages.{architecture}")
    efi = hardware.uefi()
    return [name for name in listed.split() if efi or name not in SECURE_BOOT]


def _install(package: Path, names: list[str]) -> None:
    """NAMES installed. One that cannot be had (tpm2-tools: only the sign-in with a PIN or a badge) does not keep the
    others off the device: what stays out is written down."""
    try:
        _try(package, lambda: apt.add(*names))
        return
    except apt.Refused as why:
        if len(names) == 1:
            _miss(names, why)
            return
    out: dict[str, list[str]] = {}
    for name in names:
        try:
            _try(package, partial(apt.add, name))
        except apt.Refused as why:
            out.setdefault(str(why), []).append(name)
    for reason, left in out.items():
        _miss(left, reason)


def _add(package: Path, wanted: list[str]) -> None:
    work.MISSING.unlink(missing_ok=True)
    shutil.rmtree(_ours(), ignore_errors=True)
    here = apt.installed()
    # not resolved on a device still on the network of before 0.5.0 (net/migrate.py moves it at the next start): its
    # setup takes resolv.conf over at once
    waits = {"systemd-resolved"} if OLD_NETWORK.exists() else set()
    missing = [name for name in wanted if name not in here and name not in waits]
    if "systemd-resolved" in waits and (brought := _brought(package)).is_dir():
        # installed at the next start (net/migrate_device.py), when the folder of the update is gone
        shutil.rmtree(KEPT_FOR_THE_NETWORK, ignore_errors=True)
        shutil.copytree(brought, KEPT_FOR_THE_NETWORK)
    if not missing:
        return
    _log(f"installing missing packages: {' '.join(missing)}")
    _install(package, missing)


def _kernel() -> None:
    """A Raspberry Pi with Debian's kernel moves to Raspberry Pi's (otr/rpi.py)."""
    if not rpi.due():
        return
    _log("moving to the kernel of Raspberry Pi")
    try:
        rpi.switch()
    except (apt.Refused, OSError) as why:
        _miss(rpi.PACKAGES, why)


def _keep(names: Iterable[str]) -> None:
    """Never taken away by an autoremove, also when they came with a package that goes."""
    here = apt.installed()
    if there := [name for name in names if name in here]:
        shell.succeeds("apt-mark", "manual", *there)


def _drop() -> None:
    """With what only they had brought, and only when nothing else goes with them: a site that installed a program
    needing one keeps it."""
    names = GONE if OLD_KIOSK.exists() else GONE + GONE_WITH_THE_OLD_KIOSK
    if not apt.installed().keys() & set(names):
        return
    try:
        before = apt.orphans()
        apt.remove(*names)
        apt.sweep(before)
    except apt.Refused as why:
        _log(f"kept, {why}: {' '.join(names)}")


def listed(package: Path) -> int:
    wanted = _wanted(package)
    _keep(("ifupdown", "dhcpcd-base"))  # the network of before 0.5.0, to go back to it
    _add(package, [name for name in wanted if name not in rpi.PACKAGES])  # those of a Pi come with its kernel
    _kernel()
    _keep(wanted)
    _drop()
    return 0


def _for_here(deb: Path, here: dict[str, str], back: bool) -> bool:
    shown = shell.output("dpkg-deb", "-W", "--showformat=${Package}\n${Version}\n${Architecture}", deb)
    name, version, architecture = shown.split("\n")
    if architecture not in (device.architecture(), "all"):
        return False
    has = here.get(name)
    return has != version if back else has is None or not work.reaches(has, version)


def debs(package: Path, *, back: bool = False) -> list[Path]:
    """The .deb files of PACKAGE to install here: newer than what the device has, or any other version when going BACK.
    Of debs/ and debs/ARCHITECTURE those for this device: a Raspberry Pi never gets the FreeRDP of a PC."""
    here = apt.installed()
    folders = (package / "debs", package / "debs" / device.architecture())
    return [deb for folder in folders for deb in sorted(folder.glob("*.deb")) if _for_here(deb, here, back)]


def _without_the_tpm(package: Path, chosen: list[Path]) -> list[Path]:
    """Its provider needs libraries of Debian: when they cannot be had the others are installed without it."""
    others = [deb for deb in chosen if not deb.name.startswith(f"{TPM}_")]
    if others != chosen:
        try:
            _try(package, lambda: apt.cost("install", "--no-install-recommends", *chosen))
        except apt.Refused as why:
            _ours().mkdir(parents=True, exist_ok=True)
            for deb in set(chosen) - set(others):
                shutil.copy(deb, _ours())
            _miss([TPM], why)
            return others
    return chosen


def new_enough(freerdp: str) -> bool:
    """A FreeRDP of this version, one that this version of OpenThinRDP works with; "" = none."""
    return bool(freerdp) and work.reaches(freerdp, FREERDP_NEEDED)


def freerdp() -> int:
    """0 when the FreeRDP installed is one this version works with; else 1, and why as the last line."""
    has = device.freerdp()
    if new_enough(has):
        return 0
    _log(f"ERROR: this version needs FreeRDP {FREERDP_NEEDED} or later, the device has {has or 'none'}")
    return 1


def carried(package: Path) -> int:
    newer = debs(package)
    if not newer:
        return freerdp()
    try:
        before = apt.orphans()
    except apt.Refused as why:  # packages left broken: the install below says what is wrong with them
        _log(f"what is needed by nothing not looked for: {why}")
        before = None
    if chosen := _without_the_tpm(package, newer):
        names = " ".join(deb.name for deb in chosen)
        try:
            _try(package, lambda: apt.add(*chosen))
        except apt.Refused as why:
            _log(f"ERROR: installing {names}: {why}")
            return 1
        _log(f"installed: {names}")
    # openthinrdp-x11-tools takes the place of x11-xserver-utils, which had brought a C preprocessor
    try:
        if before is not None:
            apt.sweep(before)
    except apt.Refused as why:
        _log(f"kept, {why}: what these packages left needed by nothing")
    return freerdp()


def main(arguments: list[str]) -> int:
    match arguments:
        case ["listed"]:
            return listed(Path.cwd())
        case ["carried"]:
            return carried(Path.cwd())
        case ["freerdp"]:
            return freerdp()
    print("usage: run updates.packages listed | carried | freerdp", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
