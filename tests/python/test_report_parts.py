"""What is taken from the folder and what goes to it: every step of a report, the trust of the files, the mount."""

import contextlib
import os
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast
from unittest import mock

import fakes
from otr.report import run
from otr.report.share import Share
from recorder import settings
from report_parts_room import Mode
from report_room import Folder

NO_SHARE = cast(Share, None)  # nothing of the folder is used before the answer


class Sent(Folder):
    def setUp(self) -> None:
        super().setUp()
        self.log = self.dir / "log/report.log"
        self.events_file = self.dir / "ev"
        self.events_file.write_text("one\n")
        self.status = self.dir / "status.txt"
        self.status.write_text("HOSTNAME=pc\n")
        fakes.patch_all(self, [(run.paths, "STATUS", self.status)])

    def there(self, name: str) -> str | None:
        file = self.share.root / name
        return file.read_text() if file.is_file() else None

    def log_text(self) -> str:
        return self.log.read_text() if self.log.exists() else ""

    def test_the_status_and_the_log_of_events(self) -> None:
        run.send(self.share, "//fs/folder", "pc", self.log)
        self.assertEqual((self.there("status/pc.txt"), self.there("status/pc-events.log")), ("HOSTNAME=pc\n", "one\n"))
        self.assertIn("sent to //fs/folder", self.log_text())
        self.assertEqual(self.state("share-name"), "pc\n")
        copy = self.share.root / "status/pc-events.log"
        os.utime(copy, (1, 1))
        run.send(self.share, "//fs/folder", "pc", self.log)
        self.assertEqual(copy.stat().st_mtime, 1)  # not changed: not written again
        for change in (lambda: self.events_file.write_text("two\n"), copy.unlink, lambda: copy.write_text("short")):
            change()
            run.send(self.share, "//fs/folder", "pc", self.log)
            self.assertEqual(copy.read_text(), self.events_file.read_text())

    def test_renamed_the_old_files_go(self) -> None:
        run.send(self.share, "f", "old", self.log)
        run.send(self.share, "f", "new", self.log)
        self.assertEqual((self.there("status/old.txt"), self.there("status/old-events.log")), (None, None))
        self.assertIsNotNone(self.there("status/new.txt"))

    def test_a_status_not_written_is_said(self) -> None:
        (self.share.root / "status/pc.txt").mkdir(parents=True)
        run.send(self.share, "//fs/folder", "pc", self.log)
        self.assertIn("ERROR: the status not written in //fs/folder", self.log_text())
        self.assertIsNone(self.there("status/pc-events.log"))
        self.events_file.unlink()
        run.send_events(self.share, "f", "pc")
        self.assertIsNone(self.state("events-sent"))

    def test_the_diagnostics_asked(self) -> None:
        made: list[str] = []
        kept: list[Path] = []
        fakes.patch_all(self, [(run.bundle, "collect", made.append), (run.bundle, "keep_newest", kept.append)])
        run.diagnostics(self.share, "pc")
        self.assertEqual(made, [])
        self.put("diag/pc.request", "")
        for n in (1, 2):
            run.diagnostics(self.share, "pc")
        self.assertEqual(made, ["requested"])
        os.utime(self.share.root / "diag/pc.request", (5, 5))
        fakes.patch_all(self, [(run.bundle, "collect", mock.Mock(side_effect=OSError))])
        for n in (1, 2):
            run.diagnostics(self.share, "pc")
        self.assertEqual(self.events().count("the bundle could not be made"), 1)
        fakes.patch_all(self, [(run.bundle, "collect", made.append)])
        run.diagnostics(self.share, "pc")
        self.assertEqual((made[-1], (self.dir / "state/diag-request-failed").exists()), ("requested", False))
        self.assertEqual((self.dir / "state/diag-request-done").stat().st_mtime, 5)

    def test_the_bundles_that_wait(self) -> None:
        (self.dir / "state/diag").mkdir()
        (self.dir / "state/diag/a.tar.gz").write_text("z")
        kept: list[Path] = []
        fakes.patch_all(self, [(run.bundle, "keep_newest", kept.append)])
        (self.share.root / "diag").mkdir()
        run.diagnostics(self.share, "pc")
        self.assertEqual((self.there("diag/a.tar.gz"), kept), ("z", [self.dir / "state/diag/sent"]))
        self.assertTrue((self.dir / "state/diag/sent/a.tar.gz").exists())


class Order(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.done: list[str] = []
        self.values: dict[str, str] = {}
        fakes.patch_all(
            self,
            (
                (run.paths, "STATE", self.room),
                (run.paths, "LOG", self.room),
                (run.paths, "STATUS", self.room / "status"),
                (run, "attempt", self.attempt),
            ),
        )

    def attempt(self, what: str, step: Any) -> None:
        self.done.append(what)
        step()

    def patch(self, owner: object, *names: str, said: str = "") -> None:
        for name in names:
            fakes.patch_all(self, [(owner, name, lambda *a, _n=name, **k: self.done.append(f"{said}{_n}"))])

    def configured(self, mode: Any) -> list[str]:
        self.done.clear()
        made = mock.Mock(mode=mode)
        fakes.patch_all(self, [(run, "Trust", lambda *_: made)])
        run.configuration(NO_SHARE, mock.Mock())
        return self.done

    def test_the_parts_of_the_configuration(self) -> None:
        self.patch(run.parts, "languages", "settings", "certificates", "ssh_keys")
        self.patch(run.site_scripts, "sync")
        self.patch(run.pictures, "sync", said="pictures ")
        expected = ["languages", "languages", "scripts", "sync", "central settings", "settings", "certificates"]
        expected += ["certificates", "SSH keys", "ssh_keys"]
        self.assertEqual(self.configured(Mode.FREE), expected + ["pictures", "pictures sync"])
        self.assertEqual(self.configured(Mode.HOLD), expected)

    def test_what_goes_to_the_mounted_folder(self) -> None:
        fakes.patch_all(self, [(run, "send", lambda *_: self.done.append("sent"))])
        fakes.patch_all(self, [(run, "diagnostics", lambda *_: self.done.append("diag"))])
        fakes.patch_all(self, [(run, "configuration", lambda *_: self.done.append("config"))])
        self.patch(run.summary, "write", said="summary ")
        self.patch(run.licensing, "take", said="licence ")
        self.patch(run.check, "check", said="update ")
        self.patch(run.notice, "check", said="notice ")
        base = ["status", "sent", "diagnostics", "diag", "licence", "licence take"]
        base += ["central configuration", "config"]
        base += ["summary", "summary write"]
        update = ["software update", "update check"]
        notice = ["security notice", "notice check"]
        for source, more in (("share", update + notice), ("github", notice), ("off", [])):
            self.done.clear()
            facts = mock.Mock(settings=settings({"UPDATE_FROM": source}))
            facts.name = "pc"
            run.exchange(mock.Mock(), "f", facts, self.room / "log")
            self.assertEqual(self.done, base + more, source)

    def test_the_updates_without_a_folder(self) -> None:
        band = self.room / "newer"
        fakes.patch_all(self, [(run.paths, "NEWER", band), (run.paths, "NOTICE", self.room / "notice")])
        self.patch(run.check, "check", said="update ")
        self.patch(run.notice, "check", said="notice ")
        self.patch(run.work, "say", said="work ")
        run.updates("github")
        self.assertEqual(self.done, ["software update", "update check", "security notice", "notice check"])
        self.done.clear()
        band.write_text("")
        for _ in range(2):
            run.updates("off")
        self.assertEqual((self.done, band.exists()), (["work say"] * 2, False))
        self.done.clear()
        run.updates("share")
        self.assertEqual(self.done, ["security notice", "notice check"])

    def facts(self, unc: str, credentials: bool = True) -> Any:
        file = self.room / "cred"
        file.unlink(missing_ok=True)
        if credentials:
            file.write_text("x")
        made = mock.Mock(settings=settings({"MGMT_SHARE": unc}), credentials=file)
        made.name = "pc"
        return made

    def test_the_folder_or_why_not(self) -> None:
        self.patch(run.site_scripts, "forget")
        shortened: list[tuple[object, ...]] = []
        mounted = [True]

        @contextlib.contextmanager
        def folder(*given: object) -> Iterator[mock.Mock]:
            yield mock.Mock(mounted=lambda: mounted[0], unc="//u")

        fakes.patch_all(
            self,
            (
                (run.events, "shorten", lambda *a: shortened.append(a)),
                (run, "Share", folder),
                (run, "exchange", lambda *_: self.done.append("exchange")),
            ),
        )
        log = self.room / "report.log"
        run.folder(self.facts(""))
        self.assertEqual((self.done, shortened), (["scripts", "forget"], [(log, 500, 300)]))
        self.assertIn("no management folder", log.read_text())
        self.done.clear()
        run.folder(self.facts("//s/f", credentials=False))
        self.assertIn("no credentials in", log.read_text())
        self.assertEqual(self.done, [])
        run.folder(self.facts("//s/f"))
        self.assertEqual(self.done, ["exchange"])
        mounted[0] = False
        run.folder(self.facts("//s/f"))
        self.assertEqual(self.done, ["exchange"])
        self.assertIn("ERROR: management folder //u not reachable", log.read_text())

    def reported(self, **values: str) -> list[str]:
        self.done.clear()
        facts = mock.Mock(settings=settings(values))
        fakes.patch_all(
            self,
            (
                (run.conf, "for_a_program", lambda: settings(values)),
                (run.status, "Facts", lambda: facts),
                (run.status, "collect", lambda _: "ST"),
                (run, "folder", lambda _: self.done.append("folder()")),
                (run, "updates", lambda source: self.done.append(f"updates {source}")),
                (run, "statistics", lambda level: self.done.append(f"stats {level}")),
                (run.shell, "code", lambda *a: self.done.append(" ".join(map(str, a[1:])))),
                (run.device, "updating", lambda: self.updating),
            ),
        )
        self.patch(run.events, "shorten")
        self.patch(run.scripts, "start")
        self.patch(run.splash, "check", said="splash ")
        self.patch(run.licensing, "fetch", said="licence ")
        run.report()
        return self.done

    def test_every_step_of_a_report(self) -> None:
        self.updating = None
        steps = ["VPN", "net.vpn check", "date of the licence", "events", "shorten", "status of the device"]
        steps += ["management folder", "folder()", "list of the licences", "licence fetch"]
        steps += ["updates", "updates share", "anonymous data", "stats errors", "settings of the folder"]
        steps += ["settings.folder", "script of the start", "start", "boot splash", "splash check"]
        steps += ["anonymous data", "stats "]
        self.assertEqual(self.reported(VPN="wireguard", UPDATE_FROM="share", ANON_STATS="errors"), steps)
        self.assertEqual((self.room / "status").read_text(), "ST")
        self.updating = 5
        for stamp in ("stats-sent", "central-common.conf"):
            (self.room / stamp).write_text("")
            done = self.reported(VPN="off")
            self.assertNotIn("VPN", done)
            self.assertEqual(done.count("anonymous data"), 1, stamp)
            self.assertNotIn("settings of the folder", done)
            (self.room / stamp).unlink()
        with mock.patch.object(run.conf, "for_a_program", return_value=None):
            self.done.clear()
            run.report()
        self.assertEqual(self.done, [])

    def test_the_statistics_in_a_unit_of_their_own(self) -> None:
        asked: list[Any] = []
        fakes.patch_all(self, [(run.shell, "apart", lambda *a, **k: asked.append((a, k)))])
        run.statistics("off")
        (unit, _program, what), options = asked[0]
        self.assertTrue(unit.startswith(f"openthinrdp-stats-{os.getpid()}-"))
        self.assertEqual((what, options), ("stats", {"options": ["--setenv=OTR_STATS_ANON=off"]}))

    def test_one_report_at_a_time(self) -> None:
        fakes.patch_all(
            self,
            (
                (run.paths, "LOG", self.room / "a/log"),
                (run.paths, "STATE", self.room / "b/state"),
                (run.work, "DIR", self.room / "c/work"),
                (run, "report", lambda: self.done.append("report")),
            ),
        )
        for _ in range(2):
            self.assertEqual(run.main(), 0)
        with run.files.locked(self.room / "b/state/report.lock", 0):
            self.assertEqual(run.main(), 0)
        self.assertEqual(self.done, ["report"] * 2)


if __name__ == "__main__":
    unittest.main()
