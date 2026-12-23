"""Is there an update for this device, and may it be installed now? Run by the report every few minutes.

github: the project's releases, asked at most every 3 hours. A device of a management folder (share) installs only what
its site published there, never a release by itself. Never an older version than the running one, unless UPDATE_TO names
it."""

import fcntl
import hashlib
import re
import shutil
import time
from pathlib import Path

from .. import conf, device, disk, files, paths, shell, signed
from ..events import event
from ..settings import central
from . import work
from .source import INDEX, Folder, Index, Release, Silent, Source, get_signed, unpack

ASKED = paths.KIOSK_RUN / "openthinrdp-update-now"  # "Update now" pressed on the sign-in screen
ANSWER = paths.RUN / "openthinrdp-update-answer"  # for who pressed it: "started", or why not
LIVE_OLD = paths.RUN / "openthinrdp-live-old"  # for the sign-in screen: this stick has to be written again
OLDEST = "0.2.0"  # the first version that knows UPDATE_TO: an older one would go straight up again
PAUSE = 3 * 3600
GUESS = 50 << 10  # KB: the size of a package not downloaded yet


class Ends(Exception):
    """The check ends here. Its text is the new status; without one the last stays."""


def outside(hours: str, hour: int) -> bool:
    """HOUR is not in HOURS ("02-05", also across midnight: "22-06")."""
    found = re.fullmatch(r"(\d{1,2})-(\d{1,2})", hours)
    if not found:
        return False
    start, end = int(found[1]), int(found[2])
    return not start <= hour < end if start < end else end <= hour < start


def _once(mark: Path, text: str, said: str) -> None:
    """The event only when MARK does not hold TEXT already."""
    if (files.read(mark) or "").strip() != text:
        files.write(mark, f"{text}\n")
        event(said)


class Check:
    def __init__(self, folder: Path | None, *, pressed: bool) -> None:
        self.settings = conf.Layers()
        self.folder, self.pressed = folder, pressed
        self.at_once = pressed or work.younger(work.NOW, 3600)
        self.managed = central.managed()
        self.to = self.settings.get("UPDATE_TO") or "latest"
        self.note = "" if self.to == "latest" else f", UPDATE_TO={self.to}"
        self.channel = "share" if folder else "github"
        self.repository = self.settings.get("UPDATE_GITHUB")

    def run(self) -> None:
        """Ends unless an install was started."""
        self._newer()
        if self.to != "latest":
            if not work.VERSION.fullmatch(self.to):
                raise Ends(f"IGNORED: UPDATE_TO={self.to} is not a version")
            if not work.reaches(self.to, OLDEST):
                raise Ends(f"IGNORED: UPDATE_TO={self.to}, going back is possible to {OLDEST} or later")
        source, index = self._find()
        _retry_missing()
        back = self._wanted(index)
        package = self._download(source, index)
        self._allowed(index, back)
        self._start(index, package, back)

    # the index

    def _newer(self) -> None:
        """A managed device only says that the project has a newer version (updates\\available, put there by the
        manager), until the site ignores it; never when it misses a security fix."""
        band, running = "", work.running()
        if self.folder and running:
            copy = work.DIR / "available.txt"
            keys = [signed.project()]
            try:
                there = get_signed(Folder(self.folder / "updates/available"), INDEX, copy, keys)
                if there:
                    signed.verify("available", copy, keys)
            except (Silent, signed.Refused):
                there = False
            index = Index.read(copy) if there else None
            if index and not work.reaches(running, index.version):
                missing = bool(index.security_since) and not work.reaches(running, index.security_since)
                if missing or self.settings.get("UPDATE_IGNORE") != index.version:
                    band = f"version={index.version}\nsecurity_missing={'yes' if missing else 'no'}\n"
        if not band:
            work.NEWER.unlink(missing_ok=True)
        elif files.read(work.NEWER) != band:
            files.write(work.NEWER, band)

    def _keys(self) -> list[signed.Key]:
        project, site = signed.project(), signed.site()
        if not self.folder:
            keys = [project]
        else:  # with UPDATE_KEY=site only its own, once the device has it: a device is never left without updates
            keys = [site] if self.settings.get("UPDATE_KEY") == "site" and site.there else [project, site]
        if not any(key.there for key in keys):
            raise Ends("updates disabled: no signing key")
        return keys

    def _find(self) -> tuple[Source, Index]:
        """The index of the version to have, signed and valid, and where its package is."""
        keys, copy = self._keys(), work.DIR / INDEX
        try:
            source = self._published(copy, keys) if self.folder else self._released(copy, keys)
        except Silent:
            at = "share" if self.folder else f"github {self.repository}, not reachable"
            raise Ends(f"no update found ({at}), {work.now()}") from None
        digest = hashlib.sha256(copy.read_bytes()).hexdigest()
        try:
            signed.verify(self.channel, copy, keys)
        except signed.NotSigned:
            _once(work.DIR / "bad-signature", digest, f"update from {self.channel} with an INVALID signature: ignored")
            raise Ends(f"IGNORED: invalid signature on {INDEX} ({self.channel})") from None
        except signed.Refused as why:
            _once(work.DIR / "bad-signature", f"pq {digest}", f"update from {self.channel} refused: {why}")
            raise Ends(f"IGNORED: {INDEX} ({self.channel}): {why}") from None
        index = Index.read(copy)
        if not index:
            raise Ends(f"IGNORED: {INDEX} not valid")
        if self.to not in ("latest", index.version):
            raise Ends(f"IGNORED: UPDATE_TO={self.to} but the index found is for {index.version} ({self.channel})")
        return source, index

    def _published(self, copy: Path, keys: list[signed.Key]) -> Source:
        source = Folder(self.folder / "updates")
        if self.to == "latest":
            if not get_signed(source, INDEX, copy, keys):
                raise Ends("no update published in the management folder")
        elif not get_signed(source, f"versions/{self.to}.txt", copy, keys):
            raise Ends(f"UPDATE_TO={self.to}: this version is not in the management folder (updates\\versions)")
        return source

    def _released(self, copy: Path, keys: list[signed.Key]) -> Source:
        beta = self.to == "latest" and self.settings.get("UPDATE_CHANNEL") == "beta"
        asked = f"{self.to} {'beta' if beta else 'stable'}"
        answered = work.github_answered()
        if not self.at_once and work.younger(answered, PAUSE) and (files.read(answered) or "").strip() == asked:
            raise Ends
        answered.unlink(missing_ok=True)  # only an answer makes the next check wait
        source: Source | None = Release(self.repository, "" if self.to == "latest" else f"v{self.to}")
        if not get_signed(source, INDEX, copy, keys):
            source = None
        if beta:
            source = self._beta(copy, keys, source)
        files.write(answered, f"{asked}\n")
        if not source:
            raise Ends(f"no update found (github {self.repository}), {work.now()}")
        return source

    def _beta(self, copy: Path, keys: list[signed.Key], release: Source | None) -> Source | None:
        """The release tagged "beta", when its version is newer than the last release. A newer release takes its place
        by itself."""
        beta, other = Release(self.repository, "beta"), work.DIR / "LATEST.beta"
        if not get_signed(beta, INDEX, other, keys):
            return release
        version, last = (conf.parse(files.read(file)).get("version", "") for file in (other, copy))
        if not version or (release and last and work.reaches(last, version)):
            return release
        for suffix in ("", ".sig", ".mldsa"):
            Path(f"{copy}{suffix}").unlink(missing_ok=True)
            if (part := Path(f"{other}{suffix}")).exists():
                part.rename(f"{copy}{suffix}")
        self.note += ", beta"
        return beta

    # this device

    def _wanted(self, index: Index) -> bool:
        """The version is to be installed on this device; True = it goes back to it."""
        version, running, attempts = index.version, work.running(), work.Attempts(index.version)
        if version == running:
            raise Ends(f"up to date: {version} ({self.channel}{self.note}, {work.now()}){work.degraded()}")
        back = bool(running) and work.reaches(running, version)
        if back and self.to == "latest":
            raise Ends(f"up to date: {running} ({self.channel} has {version}, older: ignored)")
        if device.keeps_nothing():
            if not self.folder and not back:
                files.write(LIVE_OLD, f"{running} {version}\n")
            raise Ends(
                "SKIPPED: a live system that keeps nothing (no settings partition in use): an update now "
                "would be lost at "
                "the next start"
            )
        if self.pressed:
            attempts.count = 0
        if attempts.count >= attempts.MOST:
            raise Ends(f"ERROR {version}: 3 failed attempts, not retrying (log {paths.LOG}/update-{version}.log)")
        if attempts.count and attempts.pausing:
            raise Ends
        return back

    def _download(self, source: Source, index: Index) -> Path:
        """The package, here and whole. It must fit three times over: itself, unpacked, and what it installs."""
        package, version = work.DIR / index.package, index.version
        cut = Path((files.read(work.DIR / "unfinished") or "").strip())  # lib/resume.sh: still to be finished
        for old in [*work.DIR.glob("pkg-*"), *work.DIR.glob("*.tar.gz"), *work.DIR.glob("*.part")]:
            if old not in (work.package(version), package, cut):
                shutil.rmtree(old) if old.is_dir() else old.unlink()
        if not index.is_of(package):
            published = self.folder / "updates" / index.package if self.folder else package
            self._room(version, (published.stat().st_size >> 10 if published.is_file() else GUESS) * 3)
            part = Path(f"{package}.part")
            try:
                got = source.get(index.package, part)
            except Silent:
                got = False
            whole = got and index.is_of(part)
            if not whole:
                part.unlink(missing_ok=True)
                raise Ends(
                    f"ERROR {version}: package hash differs from {INDEX} (incomplete copy?)"
                    if got
                    else f"ERROR {version}: download of {index.package} failed ({self.channel})"
                )
            part.rename(package)
        self._room(version, (package.stat().st_size >> 10) * 2)
        return package

    def _room(self, version: str, kb: int) -> None:
        said, short = work.DIR / f"room-{version}", disk.lacks(kb)
        if not short:
            said.unlink(missing_ok=True)
            return
        if not said.exists():
            said.touch()
            event(f"software update {version} waits: {short}")
        raise Ends(f"SKIPPED {version}: {short} ({self.channel})")

    def _allowed(self, index: Index, back: bool) -> None:
        """A managed device crosses a major version (one that changes how a session connects or runs) once the manager
        released it (UPDATE_MAJOR), and installs in its UPDATE_HOURS. Any other installs at once: left old, it keeps the
        faults fixed since."""
        if not self.managed:
            return
        version, major, released = index.version, index.major, self.settings.get("UPDATE_MAJOR")
        crosses = major and not back and not work.reaches(work.running(), major) and work.reaches(version, major)
        if crosses and not (released and work.reaches(released, major)):
            raise Ends(
                f"found {version} ({self.channel}): major update ({major}), installed once it is released "
                "from the manager"
            )
        hours = self.settings.get("UPDATE_HOURS")
        if not self.at_once and outside(hours, time.localtime().tm_hour):
            start, end = (int(hour) for hour in hours.split("-"))
            raise Ends(
                f"found {version} ({self.channel}{self.note}): installs between {start}:00 and {end}:00 (UPDATE_HOURS)"
            )

    def _start(self, index: Index, package: Path, back: bool) -> None:
        """The install, in a unit of its own."""
        version, attempts = index.version, work.Attempts(index.version)
        if not unpack(package, work.package(version)):
            raise Ends(f"ERROR {version}: package cannot be extracted")
        work.NOW.unlink(missing_ok=True)
        # said and counted first: the install, already running when systemd-run returns, writes its own after it
        going = f"going back from {work.running()}, " if back else ""
        work.say(f"found {version} ({self.channel}{self.note}): {going}install started")
        attempts.count += 1
        if not shell.succeeds(
            "systemd-run",
            "--unit=openthinrdp-update",
            "--collect",
            "--no-block",
            "--property=Nice=10",
            paths.HOME / "auto-update.sh",
            "install",
            version,
            *(["downgrade"] if back else []),
        ):
            attempts.count -= 1
            raise Ends(
                f"ERROR {version}: the install could not be started (systemd-run), tried again at the next check"
            )
        if back:
            event(f"software update: going back from {work.running()} to {version} (UPDATE_TO)")


def _retry_missing() -> None:
    """The packages the last update could not install, again at most once an hour."""
    packages, tried = (files.read(work.MISSING) or "").split(), work.DIR / "packages-retry"
    if not packages or work.younger(tried, 3600):
        return
    tried.touch()
    done = shell.call(
        "common apt",
        'DEBIAN_FRONTEND=noninteractive dpkg --configure -a; apt_update; [ -z "$(apt_fits "$@")" ] && apt_install "$@"',
        *packages,
    )
    if done.returncode == 0:
        work.MISSING.unlink(missing_ok=True)
        event(f"software update: the packages that were missing are installed now: {' '.join(packages)}")


def check(folder: Path | None = None) -> None:
    """FOLDER = the management folder, mounted; None = GitHub."""
    with open(work.DIR / "check.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if device.updating() is not None:
            return
        pressed = not folder and ASKED.is_file()
        answer = "failed"
        try:
            if pressed:
                ASKED.unlink(missing_ok=True)
            Check(folder, pressed=pressed).run()
            answer = "started"
        except Ends as status:
            if text := str(status):
                work.say(text)
            answer = text or (files.read(work.STATUS) or "").strip()
        finally:
            if pressed:
                files.write(ANSWER, f"{answer}\n")
