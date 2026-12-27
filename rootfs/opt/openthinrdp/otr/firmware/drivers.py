"""Which firmware the hardware uses: the files its drivers declare (as initramfs-tools asks them), those the kernel
looked for and did not find, and the packages of the drivers that declare nothing."""

import glob
import re
from fnmatch import fnmatchcase
from pathlib import Path

from .. import files, hardware, shell
from .catalog import bare

MODULES = Path("/proc/modules")
# Checked against the kernel 6.12 of Debian 13: of the files of these packages (494 of sof-signed, 1161 of cirrus) at
# most one is declared by any module
UNDECLARED = {
    "firmware-sof-signed": ("snd_sof*",),
    "firmware-intel-sound": ("snd_soc_avs", "snd_soc_skl", "snd_soc_catpt", "snd_intel_sst_core", "snd_soc_sst_*"),
    "firmware-cirrus": (
        "snd_soc_cs35l*",
        "snd_hda_scodec_cs35l*",
        "cs_dsp",
        "snd_soc_cs42l43",
        "snd_soc_wm_adsp",
    ),
    "firmware-ti-connectivity": ("wlcore", "wl12xx", "wl18xx"),
    "firmware-nvidia-gsp": ("nouveau",),
}
NOT_FOUND = re.compile(r"Direct firmware load for (\S+) failed|firmware: failed to load (\S+)")


def loaded() -> set[str]:
    """The drivers of a running system."""
    return {line.split()[0] for line in files.lines(files.read(MODULES))}


def of_kernel(kernel: str) -> set[str]:
    """The drivers KERNEL would load for the devices present, as udev does it, and the modules those need. For the
    system being installed: the kernel of the installer loads few drivers, none for the graphics."""
    aliases = {hardware.read(file) for file in (hardware.SYS / "devices").rglob("modalias")} - {""}
    drivers = {name for a in aliases for name in shell.output("modprobe", "-S", kernel, "-R", a).split()}
    needed = [shell.output("modprobe", "-S", kernel, "--show-depends", name) for name in drivers]
    drivers.update(re.findall(r"^insmod .*/([^/]+?)\.ko", "\n".join(needed), re.MULTILINE))
    return {name.replace("-", "_") for name in drivers}


def not_found() -> list[str]:
    """The files the kernel asked for since the start and the disk did not have."""
    log = shell.output("journalctl", "-k", "-b", "-q", "--no-pager", "-o", "cat")
    return [first or second for first, second in NOT_FOUND.findall(log)]


def declared(drivers: set[str], kernel: str = "") -> list[str]:
    """The files they may ask for, some as patterns (brcm/brcmfmac*-pcie.*.bin)."""
    of = ("-k", kernel) if kernel else ()
    if not drivers:
        return []
    said = shell.run("modinfo", *of, "-F", "firmware", *sorted(drivers))
    if said.returncode in (shell.NOT_RUN, shell.TOO_LONG):  # "they ask for none" would leave the hardware without
        raise OSError("modinfo did not answer")
    return files.lines(said.stdout)


def packages(wanted: list[str], drivers: set[str], catalog: dict[str, str]) -> set[str]:
    """The packages with the files WANTED, and those of the DRIVERS that declare none."""
    names = {bare(name) for name in wanted}
    patterns = [glob.translate(name, include_hidden=True) for name in names if "*" in name or "?" in name]
    matches = re.compile("|".join(patterns) or r"(?!)").match
    found = {package for name, package in catalog.items() if name in names or matches(name)}
    return found | {
        package
        for package, theirs in UNDECLARED.items()
        if any(fnmatchcase(driver, pattern) for driver in drivers for pattern in theirs)
    }
