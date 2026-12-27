"""The install of a package, in the background (unit openthinrdp-update), also while a session is open."""

import contextlib
import shutil
import subprocess
from pathlib import Path

from .. import apt, device, events, files, paths, shell
from ..settings import pin
from . import packages, work

LONGEST = 3600  # seconds for install.sh, also when it is finished at the next start (update-resume.sh)


class Failed(Exception):
    """Why the version is not installed."""


def _put_back(version: str, package: Path, log: Path) -> None:
    """An install.sh knows only newer packages, and the reason to go back is often FreeRDP itself."""
    if debs := packages.debs(package, back=True):
        try:
            apt.add(*debs, options=("--allow-downgrades",), log=log)
        except apt.Refused as why:
            raise Failed(f"putting back its packages failed: {why}") from why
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
    if (inside := files.value(package / "VERSION")) != version:
        raise Failed(f"the package is of version {inside or 'unknown'}")
    apt.finish(log)  # a package left half installed by an install cut off before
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
    package, log = work.unpacked(version), paths.LOG / f"update-{version}.log"
    if not (package / "install.sh").is_file():
        work.say(f"ERROR {version}: package not found")
        return 1
    work.say(f"installing: {version} (since {work.now()})")
    events.event(f"software update {version}: installing")
    with files.locked(device.UPDATE_LOCK, LONGEST) as mine:
        if not mine:
            events.event(f"software update {version} not installed: another one is still installing")
            return 1
        pin.HANDBACK.unlink(missing_ok=True)  # under the lock: of an install that goes back, it is still wanted
        with files.shown(device.UPDATE):  # its lock says that an update runs, however it ends
            device.UPDATE.write_text(f"2 {version}\n")
            try:
                return _attempt(version, package, log, back=back)
            finally:
                device.UPDATE.unlink(missing_ok=True)
                _power_off_if_asked()


def _attempt(version: str, package: Path, log: Path, *, back: bool) -> int:
    try:
        _run(version, package, log, back=back)
        installed(version, package)
    except Exception as e:  # noqa: BLE001 - a full disk, an unreadable package: a failed install like any other
        why = str(e) if isinstance(e, Failed) else repr(e)
        attempt = work.Attempts(version).count
        with contextlib.suppress(OSError):  # the disk is still full: the event is tried all the same
            work.say(f"ERROR {version}: {why}, attempt {attempt}/{work.Attempts.MOST}, log {log}")
        with contextlib.suppress(OSError):
            events.event(f"software update {version} FAILED: {why}: {_last_line(log)}")
        return 1
    return 0


def _power_off_if_asked() -> None:
    """Shut down or Restart was pressed while the install ran."""
    if paths.POWER_ASKED.is_file():
        # not read: a restart, a device switched off far away stays off
        action = "poweroff" if device.kiosk_file(paths.POWER_ASKED.name, 16).strip() == "poweroff" else "reboot"
        events.event(f"{action} after the software update")
        shell.done("systemctl", "--no-block", action)


def installed(version: str, package: Path) -> None:
    """The end of an install, also of one finished at the next start (update-resume.sh)."""
    files.write(paths.STATE / "update-version", f"{version}\n")
    paths.NEWER.unlink(missing_ok=True)
    # an update cut off before, not finished yet, is not to be run over this one at the next start (lib/resume.sh). An
    # install.sh from before 0.5.0 knows nothing of it
    for mark in ("unfinished", "unfinished.tries"):
        (work.DIR / mark).unlink(missing_ok=True)
    work.say(f"up to date: {version} ({work.now()}){work.degraded()}")
    events.event(f"software update {version} installed{work.degraded()}")
    # only a copy the updater made: a folder installed by hand stays
    if package.is_relative_to(work.DIR):
        shutil.rmtree(package, ignore_errors=True)
    for used in [*work.DIR.glob("*.tar.gz"), *work.DIR.glob("attempts-*")]:
        used.unlink()
