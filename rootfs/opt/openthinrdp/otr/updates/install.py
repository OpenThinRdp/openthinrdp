"""The install of a package, in the background (unit openthinrdp-update), also while a session is open."""

import contextlib
import fcntl
import os
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

from .. import device, files, paths, shell
from ..settings import pin
from ..events import event
from . import work

LONGEST = 1800  # seconds for install.sh
POWER = (
    paths.KIOSK_RUN / "openthinrdp-poweroff-pending"
)  # Shut down or Restart pressed during the install: the kiosk waits for it


class Failed(Exception):
    """Why the version is not installed."""


def _others(package: Path) -> Iterator[str]:
    """The packages of Debian in PACKAGE, for this processor, that are not the version installed here."""
    pinned = (paths.ETC / "freerdp-pinned").exists()
    for deb in shell.call("common", 'pkg_debs "$1"', str(package)).stdout.decode().splitlines():
        name, version = shell.output("dpkg-deb", "-W", "--showformat=${Package}\n${Version}", deb).split("\n")
        if (
            not (pinned and ("freerdp" in name or "winpr" in name))
            and shell.output("dpkg-query", "-W", "-f", "${Version}", name) != version
        ):
            yield deb


def _put_back(version: str, package: Path, log: Path) -> None:
    """An install.sh knows only newer packages, and the reason to go back is often FreeRDP itself."""
    if debs := list(_others(package)):
        done = shell.call(
            "common apt",
            'exec >> "$1" 2>&1; shift; echo "going back: $*"; apt_install --allow-downgrades "$@"',
            str(log),
            *debs,
        )
        if done.returncode:
            raise Failed("putting back its packages failed")
    # before 0.5.0 the PIN of the settings is read from the settings files
    if not work.reaches(version, "0.5.0"):
        try:
            pin.hand_back()
        except OSError as e:
            raise Failed(f"the PIN of the settings could not be kept: {e.strerror}") from e


def _last_line(log: Path) -> str:
    lines = (files.read(log) or "").split("\n")
    return next((line for line in reversed(lines) if line.strip()), "")[:150]


def _run(version: str, package: Path, log: Path, *, back: bool) -> None:
    if (inside := (files.read(package / "VERSION") or "").strip()) != version:
        raise Failed(f"the package is of version {inside or 'unknown'}")
    with log.open("wb") as out:
        # a package left half installed by an install cut off before
        subprocess.run(
            ["dpkg", "--configure", "-a"],
            env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"},
            stdout=out,
            stderr=subprocess.STDOUT,
            check=False,
        )
    if back:
        _put_back(version, package, log)
    with log.open("ab") as out:
        try:
            code = subprocess.run(
                ["bash", "./install.sh"],
                cwd=package,
                timeout=LONGEST,
                stdout=out,
                stderr=subprocess.STDOUT,
                check=False,
            ).returncode
        except subprocess.TimeoutExpired:
            raise Failed(f"install failed (not done in {LONGEST // 60} minutes)") from None
    if code:
        raise Failed(f"install failed (code {code})")


def install(version: str, *, back: bool) -> int:
    package, log = work.package(version), paths.LOG / f"update-{version}.log"
    if not (package / "install.sh").is_file():
        work.say(f"ERROR {version}: package not found")
        return 1
    work.say(f"installing: {version} (since {work.now()})")
    event(f"software update {version}: installing")
    pin.HANDBACK.unlink(missing_ok=True)
    with device.UPDATE.open("a") as progress:  # its lock says that an update runs, however it ends
        fcntl.flock(progress, fcntl.LOCK_EX)
        device.UPDATE.write_text(f"2 {version}\n")
        try:
            return _attempt(version, package, log, back=back)
        finally:
            device.UPDATE.unlink(missing_ok=True)
            _power_off_if_asked()


def _attempt(version: str, package: Path, log: Path, *, back: bool) -> int:
    try:
        _run(version, package, log, back=back)
        _installed(version, package)
    except Exception as e:  # a full disk, a package that cannot be read: a failed install like any other
        why = str(e) if isinstance(e, Failed) else repr(e)
        attempt = work.Attempts(version).count
        with contextlib.suppress(OSError):  # the disk is still full: the event is tried all the same
            work.say(f"ERROR {version}: {why}, attempt {attempt}/{work.Attempts.MOST}, log {log}")
        with contextlib.suppress(OSError):
            event(f"software update {version} FAILED: {why}: {_last_line(log)}")
        return 1
    return 0


def _power_off_if_asked() -> None:
    """Shut down or Restart was pressed while the install ran."""
    if POWER.is_file():
        action = "reboot" if (files.read(POWER) or "").strip() == "reboot" else "poweroff"
        event(f"{action} after the software update")
        shell.succeeds("systemctl", "--no-block", action)


def _installed(version: str, package: Path) -> None:
    files.write(paths.STATE / "update-version", f"{version}\n")
    work.NEWER.unlink(missing_ok=True)
    work.say(f"up to date: {version} ({work.now()}){work.degraded()}")
    event(f"software update {version} installed{work.degraded()}")
    shutil.rmtree(package, ignore_errors=True)
    for used in [*work.DIR.glob("*.tar.gz"), *work.DIR.glob("attempts-*")]:
        used.unlink()
