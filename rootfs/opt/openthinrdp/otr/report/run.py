"""report.sh: the status of this device, the management folder, the updates, the anonymous data. Runs as root every few minutes
(openthinrdp-report.timer), at boot and at every new event (.path).

In the folder: status\\<hostname>.txt and -events.log, status\\SUMMARY.csv, config\\ (central settings, groups, languages,
certificates, SSH keys, jobs, branding), updates\\ (signed updates), diag\\ (diagnostics asked by the manager).
The order is a contract: the status first; the folder unmounted always; the central settings applied after it.
"""
import fcntl
import hashlib
import os
import random
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from .. import conf, device, events, files, paths, shell
from ..health import bundle
from ..updates import check, notice, work
from . import parts, status, summary
from .share import Share
from .trust import Mode, Trust

OUT = Path("/run/openthinrdp-status.txt")


def program(name: str, *args: str, env: dict[str, str] | None = None) -> None:
    subprocess.run([paths.HOME / name, *args], env={**os.environ, **env} if env else None, check=False)


def attempt(what: str, step: Callable[[], None]) -> None:
    """One part that fails is said, and the others still run."""
    try:
        step()
    except OSError as e:
        events.event(f"report: {what} failed: {e}")


def note(log: Path, text: str, mode: str = "w") -> None:
    with log.open(mode) as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")


def send_events(share: Share, folder: str, name: str) -> None:
    """The log only when it changed, or its copy is missing: a new copy would make the manager read it again."""
    if not paths.EVENTS.is_file():
        return
    stamp = f"{folder} {hashlib.sha256(paths.EVENTS.read_bytes()).hexdigest()}\n"
    sent, target = paths.STATE / "events-sent", share.root / f"status/{name}-events.log"
    if files.read(sent) == stamp and target.is_file() and target.stat().st_size == paths.EVENTS.stat().st_size:
        return
    if share.put(paths.EVENTS, f"status/{name}-events.log"):
        files.write(sent, stamp)


def send(share: Share, folder: str, name: str, log: Path) -> None:
    (share.root / "status").mkdir(exist_ok=True)
    before = paths.STATE / "share-name"
    if (old := (files.read(before) or "").strip()) and old != name:       # renamed from the settings
        for suffix in (".txt", "-events.log"):
            (share.root / f"status/{old}{suffix}").unlink(missing_ok=True)
    # the status goes at every run: the manager takes its time as "last seen"
    if share.put(OUT, f"status/{name}.txt"):
        send_events(share, folder, name)
        files.write(before, f"{name}\n")
        note(log, f"sent to {folder}")


def diagnostics(share: Share, name: str) -> None:
    """Asked by the manager (diag\\<hostname>.request newer than the last one answered); then every bundle waiting goes there."""
    request, done = share.root / f"diag/{name}.request", paths.STATE / "diag-request-done"
    failed = paths.STATE / "diag-request-failed"
    if request.is_file() and (not done.exists() or request.stat().st_mtime > done.stat().st_mtime):
        try:
            bundle.collect("requested")
        except OSError:
            if not failed.exists():         # said once, tried again at the next report
                failed.touch()
                events.event("diagnostics asked by the manager: the bundle could not be made, tried again at the next report")
        else:
            done.touch()
            failed.unlink(missing_ok=True)
    sent = paths.STATE / "diag/sent"
    for waiting in sorted((paths.STATE / "diag").glob("*.tar.gz")):
        (share.root / "diag").mkdir(exist_ok=True)
        sent.mkdir(exist_ok=True)
        if share.put(waiting, f"diag/{waiting.name}"):
            shutil.move(waiting, sent / waiting.name)
            bundle.keep_newest(sent)
            events.event(f"diagnostics in the management folder: diag\\{waiting.name}")


def exchange(share: Share, folder: str, d: status.Device, log: Path) -> None:
    """Everything that goes to the mounted folder and comes back from it."""
    attempt("status", lambda: send(share, folder, d.name, log))
    attempt("diagnostics", lambda: diagnostics(share, d.name))
    try:
        trust = Trust(share, d.settings)
    except OSError as e:
        events.event(f"report: nothing taken from the management folder: {e}")
    else:
        attempt("languages", lambda: parts.languages(trust))
        attempt("central settings", lambda: parts.settings(trust, d.name, d.facts["folder_login"], d.settings))
        attempt("certificates", lambda: parts.certificates(trust))
        attempt("SSH keys", lambda: parts.ssh_keys(trust))
        if trust.mode is not Mode.HOLD:         # the pictures: nothing new while no valid manifest holds
            program("branding.sh", "sync", str(share.root), env={"OTR_CENTRAL_MODE": trust.mode,
                                                                  "OTR_MANIFEST": str(manifest_table(share, trust))})
    attempt("summary", lambda: summary.write(share, files.read(OUT) or ""))
    # copied while the folder is mounted; the install runs in the background
    if d.settings.get("UPDATE_FROM") == "share":
        attempt("software update", lambda: check.check(share.root))
    if d.settings.get("UPDATE_FROM") != "off":
        attempt("security notice", lambda: notice.check(share.root))


def manifest_table(share: Share, trust: Trust) -> Path:
    """What branding.sh needs of a valid manifest: "sha256 name" lines."""
    table = Path(share.private.name) / "manifest.tab"
    listed = trust.manifest.files if trust.manifest else {}
    files.write(table, "".join(f"{sha} {name}\n" for name, sha in listed.items()))
    return table


def folder(d: status.Device) -> None:
    unc, log = d.settings.get("MGMT_SHARE"), paths.LOG / "report.log"
    credentials = d.facts["credentials"]
    if not unc:
        note(log, f"no management folder: status only in {OUT}")
    elif not Path(credentials).is_file():
        note(log, f"no credentials in {credentials}: status only in {OUT}")
    else:
        with Share(unc, credentials, log) as share:
            if share.mounted():
                exchange(share, unc, d, log)
            else:
                note(log, f"ERROR: management folder {share.unc} not reachable", "a")


def updates(source: str) -> None:
    if source == "github":
        attempt("software update", check.check)
    elif source == "off":
        work.say("software updates off (UPDATE_FROM=off)")
        for band in (work.NEWER, notice.SHOWN):         # nor a band of a newer version or of a security notice on the sign-in screen
            band.unlink(missing_ok=True)
    # the signed security notice of the project: from GitHub on a device without a management folder
    if source != "off":
        attempt("security notice", notice.check)


def statistics(level: str) -> None:
    """The anonymous data in a unit of their own: this one is a oneshot service, and systemd ends every process it started."""
    command = paths.HOME / "stats.sh"
    setting = [f"--setenv=OTR_STATS_ANON={level}"] if level else []
    unit = f"--unit=openthinrdp-stats-{os.getpid()}-{random.randrange(1 << 16)}"
    if Path("/run/systemd/system").is_dir() and shell.succeeds("systemd-run", "--no-block", "--quiet", "--collect", unit,
                                                               *setting, command):
        return
    subprocess.Popen([command], env={**os.environ, "OTR_STATS_ANON": level}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def report() -> None:
    if conf.Layers().get("VPN") != "off":
        program("vpn.sh", "check")          # first: outside the office the folder is reached through it
    this = status.Device()
    files.write(OUT, status.collect(this))
    events.shorten()
    attempt("management folder", lambda: folder(this))
    updates(this.settings.get("UPDATE_FROM"))
    # a new device (it never sent its data nor took the central settings) sends the first with its own settings
    if not (paths.STATE / "stats-sent").exists() and not (paths.STATE / "central-common.conf").exists():
        statistics(this.settings.get("ANON_STATS"))
    # also when the folder does not answer (the last good copy); not while an update is installing: with half the files new a
    # valid setting could be refused
    if device.updating() is None:
        program("central-apply.sh")
    program("branding.sh", "splash")
    statistics("")


def main() -> int:
    for directory in (paths.LOG, paths.STATE, work.DIR):
        directory.mkdir(parents=True, exist_ok=True)
    # one report at a time (a run by hand over SSH can overlap the timer's): the second one leaves at once
    with open(paths.STATE / "report.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        report()
    return 0


if __name__ == "__main__":
    sys.exit(main())
