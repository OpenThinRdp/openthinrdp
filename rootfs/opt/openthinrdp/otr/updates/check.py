"""Is there an update for this device, and may it be installed now? Run by the report every few minutes.

github: the project's releases, asked at most every 3 hours. A device of a management folder (share) installs only what
its site published there, never a release by itself. Never an older version than the running one, unless UPDATE_TO names
it."""

import hashlib
import re
import shutil
import time
from pathlib import Path

from .. import conf, device, disk, events, files, paths, shell, signed
from ..settings import central
from . import packages, work
from .source import INDEX, Folder, Index, Release, Silent, Source, get_signed, unpack

OLDEST = "0.2.0"  # the first version that knows UPDATE_TO: an older one would go straight up again


class Ends(Exception):
    """The check ends here. Its text is the new status; without one the last stays."""


def hours_of(text: str) -> tuple[int, int] | None:
    """The first and the last hour of "02-05"; None when TEXT says no hours."""
    found = re.fullmatch(r"(\d{1,2})-(\d{1,2})", text)
    return (int(found[1]), int(found[2])) if found else None


def outside(hours: str, hour: int) -> tuple[int, int] | None:
    """HOURS ("02-05", also across midnight: "22-06") when HOUR is not in them; None: it is, or they say no hours."""
    if not (found := hours_of(hours)):
        return None
    start, end = found
    out = not start <= hour < end if start < end else end <= hour < start
    return found if out else None


class Updater:
    def __init__(self, folder: Path | None, *, pressed: bool) -> None:
        self.settings = conf.Layers()
        self.folder, self.pressed = folder, pressed
        self.at_once = pressed or files.younger(work.NOW, 3600)
        self.managed = central.managed()
        self.target = self.settings.get("UPDATE_TO") or "latest"
        self.note = "" if self.target == "latest" else f", UPDATE_TO={self.target}"
        self.channel = "share" if folder else "github"
        self.repository = self.settings.get("UPDATE_GITHUB")

    def run(self) -> None:
        """Ends unless an install was started."""
        self._say_newer_version()
        if self.target != "latest":
            if not work.VERSION.fullmatch(self.target):
                raise Ends(f"IGNORED: UPDATE_TO={self.target} is not a version")
            if not work.reaches(self.target, OLDEST):
                raise Ends(f"IGNORED: UPDATE_TO={self.target}, going back is possible to {OLDEST} or later")
        source, index = self._find()
        back = self._wanted(index)
        package = self._download(source, index)
        self._allowed(index, back)
        self._start(index, package, back)

    # the index

    def _say_newer_version(self) -> None:
        """A managed device only says that the project has a newer version (updates\\available, put there by the
        manager), until the site ignores it; never when it misses a security fix. A folder that does not answer, or a
        file that does not verify, leaves what was said."""
        band, running = "", device.version()
        if self.folder and running:
            copy = work.DIR / "available.txt"
            keys = [signed.project()]
            try:
                there = get_signed(Folder(self.folder / "updates/available"), INDEX, copy, keys)
                if there:
                    signed.verify("available", copy, keys)
            except (Silent, signed.Refused):
                return
            index = Index.read(copy) if there else None
            if index and not work.reaches(running, index.version):
                missing = bool(index.security_since) and not work.reaches(running, index.security_since)
                if missing or self.settings.get("UPDATE_IGNORE") != index.version:
                    band = f"version={index.version}\nsecurity_missing={'yes' if missing else 'no'}\n"
        if not band:
            paths.NEWER.unlink(missing_ok=True)
        elif files.read(paths.NEWER) != band:
            files.write(paths.NEWER, band)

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
            events.once(
                work.DIR / "bad-signature", digest, f"update from {self.channel} with an INVALID signature: ignored"
            )
            raise Ends(f"IGNORED: invalid signature on {INDEX} ({self.channel})") from None
        except signed.Refused as why:
            events.once(work.DIR / "bad-signature", f"pq {digest}", f"update from {self.channel} refused: {why}")
            raise Ends(f"IGNORED: {INDEX} ({self.channel}): {why}") from None
        index = Index.read(copy)
        if not index:
            raise Ends(f"IGNORED: {INDEX} not valid")
        if self.target not in ("latest", index.version):
            raise Ends(f"IGNORED: UPDATE_TO={self.target} but the index found is for {index.version} ({self.channel})")
        return source, index

    def _published(self, copy: Path, keys: list[signed.Key]) -> Source:
        assert self.folder  # asked only with a management folder
        source = Folder(self.folder / "updates")
        if self.target == "latest":
            if not get_signed(source, INDEX, copy, keys):
                raise Ends("no update published in the management folder")
        elif not get_signed(source, f"versions/{self.target}.txt", copy, keys):
            raise Ends(f"UPDATE_TO={self.target}: this version is not in the management folder (updates\\versions)")
        return source

    def _released(self, copy: Path, keys: list[signed.Key]) -> Source:
        beta = self.target == "latest" and self.settings.get("UPDATE_CHANNEL") == "beta"
        asked = f"{self.target} {'beta' if beta else 'stable'}"
        answered = work.GITHUB_ANSWERED
        if not self.at_once and files.younger(answered, work.GITHUB_PAUSE) and files.value(answered) == asked:
            raise Ends
        answered.unlink(missing_ok=True)  # only an answer makes the next check wait
        release = Release(self.repository, "" if self.target == "latest" else f"v{self.target}")
        source: Source | None = release if get_signed(release, INDEX, copy, keys) else None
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
        signed.forget(copy)
        for suffix in signed.SUFFIXES:
            if (part := Path(f"{other}{suffix}")).exists():
                part.rename(f"{copy}{suffix}")
        self.note += ", beta"
        return beta

    # this device

    def _wanted(self, index: Index) -> bool:
        """The version is to be installed on this device; True = it goes back to it."""
        version, running, attempts = index.version, device.version(), work.Attempts(index.version)
        if version == running:
            raise Ends(f"up to date: {version} ({self.channel}{self.note}, {work.now()}){work.degraded()}")
        back = bool(running) and work.reaches(running, version)
        if back and self.target == "latest":
            raise Ends(f"up to date: {running} ({self.channel} has {version}, older: ignored)")
        if device.not_kept_now():
            if not self.folder and not back:
                files.write(paths.LIVE_OLD, f"{running} {version}\n")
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
            work.GITHUB_ANSWERED.unlink(missing_ok=True)  # its answer must not put off the next try by hours
            raise Ends
        return back

    def _download(self, source: Source, index: Index) -> Path:
        """The package, here and whole. It must fit three times over: itself, unpacked, and what it installs."""
        package, version = work.DIR / index.package, index.version
        cut = Path(files.old(work.DIR / "unfinished").strip())  # lib/resume.sh: still to be finished
        for old in [*work.DIR.glob("pkg-*"), *work.DIR.glob("*.tar.gz"), *work.DIR.glob("*.part")]:
            if old not in (work.unpacked(version), package, cut):
                shutil.rmtree(old) if old.is_dir() else old.unlink()
        if not index.is_of(package):
            published = self.folder / "updates" / index.package if self.folder else None
            known = published if published and published.is_file() else None
            self._room(version, (known.stat().st_size >> 10 if known else work.GUESS) * 3)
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
            events.event(f"software update {version} waits: {short}")
        raise Ends(f"SKIPPED {version}: {short} ({self.channel})")

    def _allowed(self, index: Index, back: bool) -> None:
        """A managed device crosses a major version (one that changes how a session connects or runs) once the manager
        released it (UPDATE_MAJOR), and installs in its UPDATE_HOURS. Any other installs at once: left old, it keeps the
        faults fixed since."""
        if not self.managed:
            return
        version, major, released = index.version, index.major, self.settings.get("UPDATE_MAJOR")
        crosses = major and not back and not work.reaches(device.version(), major) and work.reaches(version, major)
        if crosses and not (released and work.reaches(released, major)):
            raise Ends(
                f"found {version} ({self.channel}): major update ({major}), installed once it is released "
                "from the manager"
            )
        hours = self.settings.get("UPDATE_HOURS")
        if not self.at_once and (window := outside(hours, time.localtime().tm_hour)):
            start, end = window
            raise Ends(
                f"found {version} ({self.channel}{self.note}): installs between {start}:00 and {end}:00 (UPDATE_HOURS)"
            )

    def _start(self, index: Index, package: Path, back: bool) -> None:
        """The install, in a unit of its own."""
        version, attempts = index.version, work.Attempts(index.version)
        # started a moment ago and not yet seen as running: its folder is not to be replaced under it
        if shell.active("openthinrdp-update"):
            raise Ends
        if not unpack(package, work.unpacked(version)):
            raise Ends(f"ERROR {version}: package cannot be extracted")
        work.NOW.unlink(missing_ok=True)
        # said and counted first: the install, already running when systemd-run returns, writes its own after it
        going = f"going back from {device.version()}, " if back else ""
        work.say(f"found {version} ({self.channel}{self.note}): {going}install started")
        attempts.count += 1
        install: list[str | Path] = [
            paths.HOME / "run",
            "updates.main",
            "install",
            version,
            *(["downgrade"] if back else []),
        ]
        if not shell.apart("openthinrdp-update", *install, options=["--property=Nice=10"]):
            attempts.count -= 1
            raise Ends(
                f"ERROR {version}: the install could not be started (systemd-run), tried again at the next check"
            )
        work.GITHUB_ANSWERED.unlink(missing_ok=True)  # a failed one is tried again in ten minutes, not in hours
        if back:
            events.event(f"software update: going back from {device.version()} to {version} (UPDATE_TO)")


def check(folder: Path | None = None) -> None:
    """FOLDER = the management folder, mounted; None = GitHub."""
    with files.locked(work.DIR / "check.lock", 0) as mine:
        if not mine or device.updating() is not None:
            return
        pressed = not folder and paths.UPDATE_ASKED.is_file()
        answer = "failed"
        try:
            if pressed:
                paths.UPDATE_ASKED.unlink(missing_ok=True)
            packages.retry_missing()  # whatever the check finds, and also when it finds nothing
            Updater(folder, pressed=pressed).run()
            answer = "started"
        except Ends as status:
            if text := str(status):
                work.say(text)
            answer = text or files.value(work.STATUS)
        finally:
            if pressed:
                files.write(paths.UPDATE_ANSWER, f"{answer}\n")
