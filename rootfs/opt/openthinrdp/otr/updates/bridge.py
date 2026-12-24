"""The step through an older release, for a device too old for the package it was offered: install.sh of the package
runs this, from the package, on a device without a management folder. What the device itself has may be too old: only
files of the package are used.

The release comes from GitHub with the same checks as any other, and its own install.sh installs it. 0 = that version is
installed; anything else = the device is as it was."""

import os
import shutil
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

from .. import conf, disk, events, files, paths, signed
from . import work
from .source import INDEX, Index, Release, Silent, get_signed, unpack

ROOTFS = Path(__file__).resolve().parents[4]  # of the package: opt/openthinrdp/otr/updates/bridge.py is in it
PROGRAMS = ROOTFS / "opt/openthinrdp"
REPOSITORY = "OpenThinRdp/openthinrdp"
DIR = work.DIR / "bridge"
WHOLE = 1750  # seconds: the updater that runs this gives it 30 minutes
LEAST = int(os.environ.get("OTR_BRIDGE_MIN", "900"))  # of them, for the install


class Failed(Exception):
    """Why the step was not made."""


def _keys() -> list[signed.Key]:
    """The key of the device, with the post-quantum one of the package when it has none yet; and the key of the package,
    which the device has just verified."""
    ours, theirs = signed.project(), signed.project(PROGRAMS)
    return [ours if ours.post_quantum else replace(ours, mldsa=theirs.mldsa), theirs]


def _fetch(version: str) -> Path:
    """The package of VERSION, checked. One of a try that had no time left to install it is not downloaded again."""
    source, copy, keys = Release(conf.Layers().get("UPDATE_GITHUB") or REPOSITORY, f"v{version}"), DIR / INDEX, _keys()
    try:
        if not get_signed(source, INDEX, copy, keys):
            raise Failed(f"no release {version} on GitHub")
        signed.verify("github", copy, keys)
        index = Index.read(copy)
        if not index or index.version != version:
            raise Failed(f"{INDEX} of {version} is not valid")
        package = DIR / index.package
        if short := disk.lacks(work.GUESS * 3):
            raise Failed(short)
        if not index.is_of(package) and not (source.get(index.package, package) and index.is_of(package)):
            raise Failed(f"{index.package} did not come whole")
    except Silent:
        raise Failed("GitHub does not answer") from None
    except signed.Refused as why:
        raise Failed(f"{INDEX} of {version}: {why}") from None
    return package


def _resume(step: str, *args: str) -> bool:
    """Cut off (power), the package installs again at the next start."""
    return (
        subprocess.run(["bash", "-c", f'. "$0/lib/resume.sh"; {step} "$@"', PROGRAMS, *args], check=False).returncode
        == 0
    )


def bridge(version: str) -> None:
    end = time.monotonic() + WHOLE
    DIR.mkdir(parents=True, exist_ok=True)
    package, folder = _fetch(version), DIR / "pkg"
    left = end - time.monotonic()
    if left < LEAST:  # an install cut by the limit would be half done
        raise TimeoutError
    if not unpack(package, folder):
        raise Failed(f"{package.name} cannot be unpacked")
    if not _resume("resume_arm", str(folder), str(ROOTFS)):
        raise Failed("the install cannot be prepared (disk full?)")
    # (OTR_BRIDGE_DEPTH: one step only)
    done = subprocess.run(
        ["bash", "./install.sh"], cwd=folder, env={**os.environ, "OTR_BRIDGE_DEPTH": "1"}, timeout=left, check=False
    )
    if done.returncode:
        raise ChildProcessError(f"its install.sh failed (code {done.returncode})")
    _resume("resume_disarm")
    # the updater that runs this would write the version of the package
    files.write(paths.STATE / "update-version", f"{version}\n")
    work.github_answered().unlink(missing_ok=True)  # the next check, by the version installed now, does not wait


def main(version: str) -> int:
    if os.environ.get("OTR_BRIDGE_DEPTH"):
        print("ERROR: a step inside a step")
        return 1
    said = f"software update {version} (the step before a newer release)"
    try:
        bridge(version)
    except TimeoutError:
        print("ERROR: the download took too long, the package is kept: installed at the next try")
        return 1
    except (ChildProcessError, subprocess.TimeoutExpired) as why:  # the package stays: the next start runs it again
        print(f"ERROR: {why}")
        events.event(f"{said} FAILED: {why}")
        return 1
    except (Failed, OSError) as why:
        print(f"ERROR: {why}")
        events.event(f"{said} FAILED: {why}")
        shutil.rmtree(DIR, ignore_errors=True)
        return 1
    events.event(f"{said} installed")
    shutil.rmtree(DIR, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
