"""run report.run: the status of this device, the management folder, the updates, the anonymous data. Runs as root
every few minutes (openthinrdp-report.timer), at boot and at every new event (.path).

In the folder: status\\<hostname>.txt and -events.log, status\\SUMMARY.csv, config\\ (central settings, groups,
languages, certificates, SSH keys, jobs, branding), updates\\ (signed updates), diag\\ (diagnostics asked by the
manager). The order is a contract: the status first; the folder unmounted always; the central settings applied after it.
"""

import hashlib
import os
import random
import shutil
import sys
import time
from collections.abc import Callable
from pathlib import Path

from .. import conf, device, events, files, licensing, paths, scripts, shell, splash
from ..health import bundle
from ..updates import check, notice, work
from . import parts, pictures, site_scripts, status, summary
from .share import Share
from .trust import Mode, Trust


def attempt(what: str, step: Callable[[], object]) -> None:
    """One part that fails is said, once until it passes or fails otherwise (every new event starts a report), and the
    others still run."""
    why = ""
    try:
        step()
    except OSError as e:
        why = f"report: {what} failed: {e}"
    except Exception as e:  # noqa: BLE001 - whatever was read, this part fails and the updates still come
        why = f"report: {what} failed: {e!r}"
    events.once(paths.STATE / f"failed-{what.replace(' ', '-')}", why)


def note(log: Path, text: str, mode: str = "w") -> None:
    with log.open(mode) as f:
        f.write(f"{time.strftime(events.TIME)} {text}\n")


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
    if (old := files.value(before)) and old != name:  # renamed from the settings
        for suffix in (".txt", "-events.log"):
            (share.root / f"status/{old}{suffix}").unlink(missing_ok=True)
    # the status goes at every run: the manager takes its time as "last seen"
    if share.put(paths.STATUS, f"status/{name}.txt"):
        send_events(share, folder, name)
        files.update(before, f"{name}\n")
        note(log, f"sent to {folder}")
    else:
        note(log, f"ERROR: the status not written in {folder}", "a")


def diagnostics(share: Share, name: str) -> None:
    """Asked by the manager (diag\\<hostname>.request newer than the last one answered); then every bundle waiting goes
    there."""
    request, done = share.root / f"diag/{name}.request", paths.STATE / "diag-request-done"
    failed = paths.STATE / "diag-request-failed"
    # the time of the request is of the server of the folder: kept as it is, never compared with our clock
    asked = request.stat().st_mtime if request.is_file() else None
    if asked is not None and (not done.exists() or asked != done.stat().st_mtime):
        try:
            bundle.collect("requested")
        except OSError:
            if not failed.exists():  # said once, tried again at the next report
                failed.touch()
                events.event(
                    "diagnostics asked by the manager: the bundle could not be made, tried again at the next report"
                )
        else:
            done.touch()
            os.utime(done, (asked, asked))
            failed.unlink(missing_ok=True)
    sent = paths.STATE / "diag/sent"
    for waiting in sorted((paths.STATE / "diag").glob("*.tar.gz")):
        (share.root / "diag").mkdir(exist_ok=True)
        sent.mkdir(exist_ok=True)
        if share.put(waiting, f"diag/{waiting.name}"):
            shutil.move(waiting, sent / waiting.name)
            bundle.keep_newest(sent)
            events.event(f"diagnostics in the management folder: diag\\{waiting.name}")


def configuration(share: Share, facts: status.Facts) -> None:
    """What the device takes from config\\ of the folder; without its trust, nothing."""
    trust = Trust(share, facts.settings)
    attempt("languages", lambda: parts.languages(trust))
    # before the jobs: one of them may run a script that came with it
    attempt("scripts", lambda: site_scripts.sync(trust))
    attempt("central settings", lambda: parts.settings(trust, facts.name, facts.folder_login, facts.settings))
    attempt("certificates", lambda: parts.certificates(trust))
    attempt("SSH keys", lambda: parts.ssh_keys(trust))
    if trust.mode is not Mode.HOLD:  # nothing new while no valid manifest holds
        attempt("pictures", lambda: pictures.sync(trust, facts.name))


def exchange(share: Share, folder: str, facts: status.Facts, log: Path) -> None:
    """Everything that goes to the mounted folder and comes back from it."""
    attempt("status", lambda: send(share, folder, facts.name, log))
    attempt("diagnostics", lambda: diagnostics(share, facts.name))
    attempt("licence", lambda: licensing.take(share))
    attempt("central configuration", lambda: configuration(share, facts))
    attempt("summary", lambda: summary.write(share, files.read(paths.STATUS) or ""))
    # copied while the folder is mounted; the install runs in the background
    if facts.settings.get("UPDATE_FROM") == "share":
        attempt("software update", lambda: check.check(share.root))
    if facts.settings.get("UPDATE_FROM") != "off":
        attempt("security notice", lambda: notice.check(share.root))


def folder(facts: status.Facts) -> None:
    unc, log = facts.settings.get("MGMT_SHARE"), paths.LOG / "report.log"
    events.shorten(log, 500, 300)  # a folder out of reach adds to it at every run
    credentials = facts.credentials
    if not unc:
        note(log, f"no management folder: status only in {paths.STATUS}")
        attempt("scripts", site_scripts.forget)
    elif not credentials.is_file():
        note(log, f"no credentials in {credentials}: status only in {paths.STATUS}")
    else:
        with Share(unc, credentials, log) as share:
            if share.mounted():
                exchange(share, unc, facts, log)
            else:
                note(log, f"ERROR: management folder {share.unc} not reachable", "a")


def updates(source: str) -> None:
    if source == "github":
        attempt("software update", check.check)
    elif source == "off":
        work.say("software updates off (UPDATE_FROM=off)")
        for band in (paths.NEWER, paths.NOTICE):  # of the sign-in screen
            band.unlink(missing_ok=True)
    # the signed security notice of the project: from GitHub on a device without a management folder
    if source != "off":
        attempt("security notice", notice.check)


def statistics(level: str) -> None:
    """The anonymous data: LEVEL instead of the setting. In a unit of their own: this one is a oneshot service, and
    systemd ends every process it started."""
    unit = f"openthinrdp-stats-{os.getpid()}-{random.randrange(1 << 16)}"
    shell.apart(unit, paths.HOME / "run", "stats", options=[f"--setenv=OTR_STATS_ANON={level}"])


def report() -> None:
    if (settings := conf.for_a_program()) is None:
        return  # no folder, VPN or updates known: nothing is sent, removed or switched
    if settings.get("VPN") != "off":  # first: outside the office the folder is reached through it
        attempt("VPN", lambda: shell.code(paths.HOME / "run", "net.vpn", "check"))
    attempt("date of the licence", licensing.note_date)
    facts = status.Facts()
    # before anything reads the log, which the kiosk writes too: never more of it in the memory of root
    attempt("events", events.shorten)
    attempt("status of the device", lambda: files.write(paths.STATUS, status.collect(facts)))
    attempt("management folder", lambda: folder(facts))
    attempt("list of the licences", licensing.fetch)
    attempt("updates", lambda: updates(facts.settings.get("UPDATE_FROM")))
    # a new device (it never sent its data nor took the central settings) sends the first with its own settings
    if not (paths.STATE / "stats-sent").exists() and not (paths.STATE / "central-common.conf").exists():
        attempt("anonymous data", lambda: statistics(facts.settings.get("ANON_STATS")))
    # also when the folder does not answer (the last good copy); not while an update is installing: with half the files
    # new a valid setting could be refused
    if device.updating() is None:
        attempt("settings of the folder", lambda: shell.code(paths.HOME / "run", "settings.folder"))
        attempt("script of the start", scripts.start)
    attempt("boot splash", splash.check)
    attempt("anonymous data", lambda: statistics(""))


def main() -> int:
    for directory in (paths.LOG, paths.STATE, work.DIR):
        directory.mkdir(parents=True, exist_ok=True)
    # one report at a time (a run by hand over SSH can overlap the timer's): the second one leaves at once
    with files.locked(paths.STATE / "report.lock", 0) as mine:
        if mine:
            report()
    return 0


if __name__ == "__main__":
    sys.exit(main())
