"""The Debian packages of the device. Whatever adds one measures it first, as apt itself does not: a disk full in the
middle of dpkg leaves half-installed packages, and a session cannot even write its key (otr/disk.py)."""

import contextlib
import re
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from pathlib import Path

from . import disk, files, paths, shell

UPDATED = paths.STATE / ".apt-updated"  # the lists were fetched by us
DAILY = Path("/var/lib/apt/periodic/update-success-stamp")  # by Debian's daily job
FRESH = 6 * 3600  # seconds: the devices of a fleet that update within minutes do not each ask the mirror again
WAIT = "DPkg::Lock::Timeout=300"  # for an apt already running, the security updates
LISTS_WAIT, LISTS_PAUSE = 300, 5  # seconds: for another fetching the lists, which WAIT does not cover
LOG_LINES = 40  # of the output of apt kept of an install that failed
PLANNED = re.compile(r"^Inst (\S+) (?:\[(\S+)\] )?\((\S+) ", re.MULTILINE)
_ONLY: list[str] = []  # options of every apt command inside only()


class Refused(Exception):
    """Why the packages of the device are as they were."""


def _run(*command: str | Path, timeout: float | None) -> subprocess.CompletedProcess[str]:
    """No question asked, and what it says in English, which is read here."""
    env = {"DEBIAN_FRONTEND": "noninteractive", "LC_ALL": "C.UTF-8"}
    done = shell.run(*command, stdin="", timeout=timeout, env=env, merged=True)
    if done.returncode == shell.TOO_LONG:
        raise Refused(f"{command[0]} did not finish in {shell.LONGEST // 60} minutes")
    return done


def _said(*command: str | Path, nothing: int = 0) -> str:
    """What a question about packages answers. Refused when it was not answered: that is never "none". NOTHING: the
    exit code that means there is none."""
    done = shell.run(*command)
    if done.returncode not in (0, nothing):
        raise Refused(f"{command[0]} did not answer (code {done.returncode})")
    return done.stdout


def _apt(*arguments: str | Path, timeout: float | None = None) -> subprocess.CompletedProcess[str]:
    """No limit where the packages change: one stopped half way leaves them broken, and apt gives up by itself on a lock
    or a mirror."""
    return _run("apt-get", *_ONLY, "-o", WAIT, *arguments, timeout=timeout)


@contextlib.contextmanager
def only(folder: Path) -> Iterator[None]:
    """Inside, apt knows the .deb files of FOLDER (with their Packages index) and what is installed, and no mirror:
    nothing is asked of the network. The lists of the device stay as they are."""
    with tempfile.TemporaryDirectory(prefix="otr-apt-") as made:
        source, lists = Path(made, "sources.list"), Path(made, "lists")
        (lists / "partial").mkdir(parents=True)
        files.write(source, f"deb [trusted=yes] file:{folder} ./\n")
        settings = (
            f"Dir::Etc::sourcelist={source}",
            "Dir::Etc::sourceparts=-",
            f"Dir::State::lists={lists}",
            "Dir::Cache::pkgcache=",
            "Dir::Cache::srcpkgcache=",
            "APT::Sandbox::User=root",  # the folder of an update is read by root alone
        )
        _ONLY[:] = [word for setting in settings for word in ("-o", setting)]
        try:
            if _apt("update", "-q").returncode:
                raise Refused(f"apt cannot read the packages of {folder.name}")
            yield
        finally:
            _ONLY.clear()


def offline_first(folder: Path, step: Callable[[], object]) -> None:
    """STEP, of this module, with the .deb files of FOLDER (only), when it is there, and only when that is not enough
    with the mirror. Refused says why it could not be done."""
    if (folder / "Packages").is_file():
        try:
            with only(folder):
                step()
            return
        except Refused as why:
            print(f"not with the packages of the update alone ({why}): the mirror is asked", flush=True)
    refresh()
    step()


def installed(pattern: str = "*") -> dict[str, str]:
    """The packages on the device and their versions. One removed with its settings left behind is not on it, and one
    unpacked half way is not either: "dpkg -s" finds both."""
    return {name: version for status, name, version in _known(pattern) if status == "installed"}


def removed(pattern: str = "*") -> list[str]:
    """The packages removed with their settings left behind."""
    return [name for status, name, _ in _known(pattern) if status == "config-files"]


def _known(pattern: str) -> Iterator[list[str]]:
    # 1: no package matches the pattern
    said = _said("dpkg-query", "-W", "-f", "${db:Status-Status}\t${Package}\t${Version}\n", pattern, nothing=1)
    return (line.split("\t") for line in files.lines(said))


def refresh(now: bool = False) -> bool:
    """The package lists, at most six hours old. Their own dates say when the mirror made them, not when they were
    fetched. NOW: a repository just added has none yet."""
    if not now and any(files.younger(stamp, FRESH) for stamp in (UPDATED, DAILY)):
        return True
    end = time.monotonic() + LISTS_WAIT
    while (done := _apt("update", "-q")).returncode:
        # the start fetches them too (run boot lists), and apt-get gives up at once on their lock
        if "Could not get lock" not in done.stdout or time.monotonic() >= end:
            return False
        time.sleep(LISTS_PAUSE)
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
    described = "".join(_said("dpkg-deb", "-f", deb) for deb in debs)
    names = re.findall(r"^Package: (\S+)", described, re.MULTILINE)
    return sum(deb.stat().st_size for deb in debs) // 1024 + _sizes(described), names


def _simulated(*arguments: str | Path) -> str:
    """The plan of "apt-get ARGUMENTS", nothing done; Refused when apt has none."""
    plan = _apt("-s", *arguments, timeout=shell.LONGEST)
    said = re.search("^E: (.*)", plan.stdout, re.MULTILINE)
    if plan.returncode or said:
        why = f": {said[1][:160]}" if said else ""
        raise Refused(f"apt refuses to {arguments[0]} it (no Internet, or no such package){why}")
    return plan.stdout


def added(*packages: str) -> list[str]:
    """What installing PACKAGES would add to the device, what they bring too."""
    plan = _simulated("install", "--no-install-recommends", *packages)
    return [name for name, was, _ in PLANNED.findall(plan) if not was]


def cost(*arguments: str | Path) -> int:
    """The KiB "apt-get ARGUMENTS" (install ..., upgrade) downloads and adds to the disk; Refused when apt would not do
    it. Only its simulation runs (-s): "--assume-no" would install what is named, as there is nothing to ask."""
    changes = PLANNED.findall(_simulated(*arguments))
    total, names = _of_files(arguments)
    if new := [f"{name}={version}" for name, _, version in changes if name not in names]:
        total += _sizes(_said("apt-cache", *_ONLY, "show", "--no-all-versions", *new))
    if old := [name for name, was, _ in changes if was]:
        total -= _sizes(_said("dpkg-query", "-W", "-f", "Installed-Size: ${Installed-Size}\n", *old))
    return max(total, 0)


def _keep(log: Path, said: str) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    files.write(log, "\n".join(files.lines(said)[-LOG_LINES:]) + "\n")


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
    taken = set(re.findall(r"^Purg (\S+)", _simulated("purge", *here), re.MULTILINE)) - set(here)
    if others := sorted(p for p in taken if not (also and re.match(also, p))):
        raise Refused(f"apt would take {' '.join(others)} with them")
    if _apt("purge", "-y", "-q", *here).returncode:
        raise Refused(f"the removal of {' '.join(here)} failed")


def orphans() -> set[str]:
    """What apt would remove as no longer needed: it came with a package that is gone."""
    return set(re.findall(r"^Remv (\S+)", _simulated("autoremove"), re.MULTILINE))


def sweep(before: Iterable[str]) -> None:
    """The orphans a change of packages made, removed. Those there BEFORE stay: a site may use them by hand."""
    remove(*sorted(orphans() - set(before)))


def finish(log: Path | None = None) -> bool:
    """The packages an install cut off left half installed; what dpkg says of it starts LOG."""
    done = _run("dpkg", "--configure", "-a", timeout=None)
    if log:
        _keep(log, done.stdout)
    return done.returncode == 0
