"""run broadcom.build KERNEL: the module of wl for that kernel, in /usr/lib/modules/KERNEL/extra (the image).
run broadcom.build new: on a device whose card runs with it, for the kernels that have none, after Debian's updates and
after one of ours. A security update of the kernel is a new kernel with a folder of modules of its own: its first start
would have no Wi-Fi.

Only the module stays: the kernel headers, DKMS and the compiler go away again."""

import re
import sys
from pathlib import Path

from .. import apt, device, events, files, hardware, paths, shell
from . import CARD

MODULES = Path("/usr/lib/modules")
BOOT = Path("/boot")
DKMS = Path("/var/lib/dkms/broadcom-sta")
LOG = paths.STATE / "wl-build.log"  # of the last build that failed
PACKAGE = "broadcom-sta-dkms"


def _compile(kernel: str) -> Path:
    """The module, where DKMS put it."""
    apt.add(f"linux-headers-{kernel}", PACKAGE, log=LOG)
    version = apt.installed(PACKAGE)[PACKAGE].partition("-")[0]
    # installing the package builds it already, for the kernels it finds
    if "installed" not in shell.output("dkms", "status", "-m", DKMS.name, "-k", kernel):
        shell.succeeds("dkms", "install", "-m", DKMS.name, "-v", version, "-k", kernel)
    built = [*DKMS.glob(f"**/{kernel}/**/wl.ko*"), *(MODULES / kernel).rglob("wl.ko*")]
    if not built:
        files.write(LOG, files.read(DKMS / version / "build/make.log") or "")
        raise apt.Refused(f"the module did not build for the kernel {kernel}")
    return built[0]


def build(kernel: str) -> None:
    """Refused says why there is no module."""
    before = apt.installed().keys()
    try:
        built = _compile(kernel)
        name, module = built.name, built.read_bytes()
    finally:
        try:
            apt.remove(*(apt.installed().keys() - before))
        except apt.Refused as why:
            events.event(f"Wi-Fi: the packages of the build of wl stayed: {why}")
    place = MODULES / kernel / "extra"
    place.mkdir(exist_ok=True)
    (place / name).write_bytes(module)
    if not shell.succeeds("depmod", "-a", kernel):
        raise apt.Refused("the module could not be put in place")


def _forget(kernel: Path) -> None:
    """A kernel Debian removed: dpkg took its files, and left the folder for the one we added."""
    for module in kernel.glob("extra/wl.ko*"):
        module.unlink()
    for folder in (kernel / "extra", kernel):
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()


def _follow(kernel: str) -> None:
    """The kernel came with Debian's updates, the module has to follow."""
    try:
        if not apt.refresh():
            raise apt.Refused("no Debian mirror")
        build(kernel)
    except apt.Refused as why:
        said = f"not built for the kernel {kernel}: {why}; tried again after the next Debian updates"
    else:
        said = f"built for the kernel {kernel}, which came with Debian's updates"
    events.event(f"Wi-Fi: Broadcom's driver (wl) {said}")


def new() -> None:
    if not device.installed() or not (files.value(CARD) or (hardware.SYS / "module/wl").is_dir()):
        return
    for folder in sorted(MODULES.iterdir()):
        kernel = folder.name
        if not (BOOT / f"vmlinuz-{kernel}").exists() and not (folder / "kernel").is_dir():
            _forget(folder)
        elif not any(folder.glob("extra/wl.ko*")):
            _follow(kernel)


def main(arguments: list[str]) -> int:
    match arguments:
        case ["new"]:
            new()
        case [kernel] if re.fullmatch(r"[0-9][\w.+-]*", kernel, re.ASCII) and (MODULES / kernel).is_dir():
            try:
                build(kernel)
            except apt.Refused as why:
                print(files.read(LOG) or "", why, sep="\n")
                return 1
        case _:
            print("usage: run broadcom.build new | KERNEL (one of /usr/lib/modules)", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
