"""The Debian packages of the device. Whatever adds one measures it first, as apt itself does not: a disk full in the
middle of dpkg leaves half-installed packages, and a session cannot even write its key (otr/disk.py)."""

import os
import re
import subprocess
import time
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

from . import disk, files, paths, shell

UPDATED = paths.STATE / ".apt-updated"  # the lists were fetched by us
DAILY = Path("/var/lib/apt/periodic/update-success-stamp")  # by Debian's daily job
FRESH = 6 * 3600  # seconds: the devices of a fleet that update within minutes do not each ask the mirror again
WAIT = "DPkg::Lock::Timeout=300"  # for an apt already running, the security updates
LOG_LINES = 40  # of the output of apt kept of an install that failed
PLANNED = re.compile(r"^Inst (\S+) (?:\[(\S+)\] )?\((\S+) ", re.MULTILINE)


class Refused(Exception):
    """Why the packages of the device are as they were."""


def _run(*command: str | Path) -> subprocess.CompletedProcess[str]:
    """No question asked, and what it says in English, which is read here."""
    return subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors=files.ERRORS,
        env={**os.environ, "DEBIAN_FRONTEND": "noninteractive", "LC_ALL": "C.UTF-8"},
        check=False,
    )


def _apt(*arguments: str | Path) -> subprocess.CompletedProcess[str]:
    return _run("apt-get", "-o", WAIT, *arguments)


def installed(pattern: str = "*") -> dict[str, str]:
    """The packages on the device and their versions. One removed with its settings left behind is not on it, and one
    unpacked half way is not either: "dpkg -s" finds both."""
    return {name: version for status, name, version in _known(pattern) if status == "installed"}


def removed(pattern: str = "*") -> list[str]:
    """The packages removed with their settings left behind."""
    return [name for status, name, _ in _known(pattern) if status == "config-files"]


def _known(pattern: str) -> Iterator[list[str]]:
    said = shell.output("dpkg-query", "-W", "-f", "${db:Status-Status}\t${Package}\t${Version}\n", pattern)
    return (line.split("\t") for line in said.splitlines())


def refresh(now: bool = False) -> bool:
    """The package lists, at most six hours old. Their own dates say when the mirror made them, not when they were
    fetched. NOW: a repository just added has none yet."""
    oldest = time.time() - FRESH
    if not now and any(stamp.exists() and stamp.stat().st_mtime > oldest for stamp in (UPDATED, DAILY)):
        return True
    if _apt("update", "-q").returncode:
        return False
    UPDATED.touch()
    return True


def _sizes(said: str) -> int:
    """The KiB to download and on the disk of the packages apt-cache, dpkg-deb or dpkg-query describes."""
    total = {"Size": 0, "Installed-Size": 0}  # bytes, KiB
    for field, number in re.findall(r"^(Size|Installed-Size): *([0-9]+)", said, re.MULTILINE):
        total[field] += int(number)
    return total["Size"] // 1024 + total["Installed-Size"]


def _of_files(paths_or_names: Sequence[str | Path]) -> tuple[int, list[str]]:
    """The KiB and the names of the .deb files among them: no index knows those."""
    debs = [path for path in map(Path, paths_or_names) if path.suffix == ".deb" and path.is_file()]
    described = "".join(shell.output("dpkg-deb", "-f", deb) for deb in debs)
    names = re.findall(r"^Package: (\S+)", described, re.MULTILINE)
    return sum(deb.stat().st_size for deb in debs) // 1024 + _sizes(described), names


def added(*packages: str) -> list[str]:
    """What installing PACKAGES would add to the device, what they bring too."""
    plan = _apt("-s", "install", "--no-install-recommends", *packages)
    return [name for name, was, _ in PLANNED.findall(plan.stdout) if not was]


def cost(*arguments: str | Path) -> int:
    """The KiB "apt-get ARGUMENTS" (install ..., upgrade) downloads and adds to the disk; Refused when apt would not do
    it. Only its simulation runs (-s): "--assume-no" would install what is named, as there is nothing to ask."""
    plan = _apt("-s", *arguments)
    if plan.returncode or re.search("^E: ", plan.stdout, re.MULTILINE):
        raise Refused("apt refuses to install it (no Internet, or no such package)")
    total, names = _of_files(arguments)
    changes = PLANNED.findall(plan.stdout)
    if new := [f"{name}={version}" for name, _, version in changes if name not in names]:
        total += _sizes(shell.output("apt-cache", "show", "--no-all-versions", *new))
    if old := [name for name, was, _ in changes if was]:
        total -= _sizes(shell.output("dpkg-query", "-W", "-f", "Installed-Size: ${Installed-Size}\n", *old))
    return max(total, 0)


def _keep(log: Path, said: str) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    files.write(log, "\n".join(said.splitlines()[-LOG_LINES:]) + "\n")


def add(*packages: str | Path, options: Sequence[str] = (), log: Path | None = None) -> None:
    """PACKAGES (names or .deb files) installed; Refused says why they are not. Without the recommended ones, as the
    image: wireguard-tools recommends modules that bring a second kernel. LOG: where the end of what apt said stays
    after a failure."""
    wanted = ("install", "--no-install-recommends", *options, *packages)
    if why := disk.lacks(cost(*wanted)):
        raise Refused(why)
    done = _apt("-y", "-q", *wanted)
    _apt("clean")  # on a small disk the downloads are what fills it
    if done.returncode == 0:
        return
    if log:
        _keep(log, done.stdout)
    first = re.search("^[EW]: .*", done.stdout, re.MULTILINE)
    raise Refused(first[0][:200] if first else "apt failed")


def remove(*packages: str, also: str = "") -> None:
    """Those of PACKAGES on the device removed with their settings, and nothing else: Refused when apt would take
    another one with them whose name does not match ALSO."""
    there = installed()
    _purge([p for p in packages if p in there], also)


def purge(*packages: str) -> None:
    """Those of PACKAGES removed before, gone with what they left: refused as remove() does."""
    left = removed()
    _purge([p for p in packages if p in left], "")


def _purge(here: list[str], also: str) -> None:
    if not here:
        return
    plan = _apt("-s", "purge", *here)
    if plan.returncode:
        raise Refused(f"apt simulation failed: {plan.stdout.strip()}")
    taken = set(re.findall(r"^Purg (\S+)", plan.stdout, re.MULTILINE)) - set(here)
    if others := sorted(p for p in taken if not (also and re.match(also, p))):
        raise Refused(f"apt would take {' '.join(others)} with them")
    if _apt("purge", "-y", "-q", *here).returncode:
        raise Refused(f"the removal of {' '.join(here)} failed")


def orphans() -> set[str]:
    """What apt would remove as no longer needed: it came with a package that is gone."""
    return set(re.findall(r"^Remv (\S+)", _apt("-s", "autoremove").stdout, re.MULTILINE))


def sweep(before: Iterable[str]) -> None:
    """The orphans a change of packages made, removed. Those there BEFORE stay: a site may use them by hand."""
    remove(*sorted(orphans() - set(before)))


def finish(log: Path | None = None) -> bool:
    """The packages an install cut off left half installed; what dpkg says of it starts LOG."""
    done = _run("dpkg", "--configure", "-a")
    if log:
        _keep(log, done.stdout)
    return done.returncode == 0
