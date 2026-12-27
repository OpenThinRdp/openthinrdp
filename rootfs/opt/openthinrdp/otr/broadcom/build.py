"""run broadcom.build KERNEL: the module of wl for that kernel, in /usr/lib/modules/KERNEL/extra (the image).
run broadcom.build new: on a device whose card runs with it, for the kernels that have none, after Debian's updates and
after one of ours. A security update of the kernel is a new kernel with a folder of modules of its own: its first start
would have no Wi-Fi.

Only the module stays: the kernel headers, DKMS and the compiler go away again."""

import re
import sys
from pathlib import Path

from .. import apt, device, events, files, hardware, paths, shell
from ..old_kernels import bootable
from . import CARD

MODULES = Path("/usr/lib/modules")
BOOT = Path("/boot")
DKMS = Path("/var/lib/dkms/broadcom-sta")
LOG = paths.STATE / "wl-build.log"  # of the last build that failed
PACKAGE = "broadcom-sta-dkms"
TOOLS = paths.STATE / "wl-build-packages"  # added for a build, until they are gone again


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


def _tidy() -> None:
    """The tools of a build removed, also those of one cut by a power cut."""
    if not (tools := files.old(TOOLS).split()):
        return
    try:
        apt.finish()  # one unpacked half way is removed only once it is whole
        apt.remove(*tools)
    except apt.Refused as why:
        events.event(f"Wi-Fi: the packages of the build of wl stayed: {why}")
    else:
        TOOLS.unlink()


def build(kernel: str) -> None:
    """Refused says why there is no module."""
    _tidy()
    tools = apt.added(f"linux-headers-{kernel}", PACKAGE)
    files.update(TOOLS, " ".join(sorted({*files.old(TOOLS).split(), *tools})))
    try:
        built = _compile(kernel)
        name, module = built.name, built.read_bytes()
    finally:
        _tidy()
    place = MODULES / kernel / "extra"
    place.mkdir(exist_ok=True)
    files.write(place / name, module)
    if not shell.succeeds("depmod", "-a", kernel):
        (place / name).unlink()  # a module depmod does not know would be taken for one that is there
        raise apt.Refused("the module could not be put in place")


def _follow(kernel: str) -> None:
    """The kernel came with Debian's updates, the module has to follow."""
    try:
        if not apt.refresh():
            raise apt.Refused("no Debian mirror")
        build(kernel)
    except (apt.Refused, OSError) as why:  # a full disk too: the other kernels are still tried
        said = f"not built for the kernel {kernel}: {why}; tried again after the next Debian updates"
    else:
        said = f"built for the kernel {kernel}, which came with Debian's updates"
    events.event(f"Wi-Fi: Broadcom's driver (wl) {said}")


def new() -> None:
    _tidy()
    if not device.installed() or not (CARD.exists() or (hardware.SYS / "module/wl").is_dir()):
        return
    for folder in sorted(MODULES.iterdir()):
        kernel = folder.name
        if not bootable(folder, BOOT):
            continue
        if not any(folder.glob("extra/wl.ko*")):
            _follow(kernel)
        elif "extra/wl.ko" not in files.old(folder / "modules.dep"):  # power cut between the module and depmod
            shell.succeeds("depmod", "-a", kernel)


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
