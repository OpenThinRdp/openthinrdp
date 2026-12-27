"""The report of the device: what it takes from the management folder and what it puts there."""

import os
import shutil
import signal
import time
from unittest import mock

from otr import conf, elsewhere, paths
from otr.report import parts, run, share, status, summary
from otr.report.trust import Manifest, Trust
from otr.updates import source
from report_room import KEY, NOW, Folder, report


class Keys(Folder):
    def setUp(self) -> None:
        super().setUp()
        (paths.ETC / "authorized_keys").write_text(KEY.format("Old", "old") + "\n")

    def keys(self, *, required: bool = False) -> str:
        parts.ssh_keys(self.trust(required=required))
        return (paths.ETC / "authorized_keys").read_text()

    def test_only_key_lines_also_from_utf16(self) -> None:
        old = self.keys()
        self.put("config/authorized_keys", "# nothing\nnot a key\n")
        self.assertEqual(self.keys(), old)
        self.assertEqual(self.keys(), old)
        self.assertEqual(self.events().count("no valid key line"), 1)
        two = f"{KEY.format('A', 'a')}\n{KEY.format('B', 'b')}\n"
        self.put("config/authorized_keys", "\ufeff" + two.replace("\n", "\r\n"))
        self.assertEqual(self.keys(), two)
        (self.share.root / "config/authorized_keys").write_bytes(KEY.format("C", "c").encode("utf-16"))
        self.assertEqual(self.keys(), KEY.format("C", "c") + "\n")

    def test_missing_once_kept_twice_back_to_the_image(self) -> None:
        old = self.keys()
        self.put("config/authorized_keys", KEY.format("A", "a"))
        new = self.keys()
        (self.share.root / "config/authorized_keys").unlink()
        self.assertEqual(self.keys(), new)
        self.assertEqual(self.keys(), old)

    def test_a_revocation_cut_before_the_keys_are_written_is_done_again(self) -> None:
        old = self.keys()
        self.put("config/authorized_keys", KEY.format("A", "a"))
        self.keys()
        (self.share.root / "config/authorized_keys").unlink()
        self.keys()
        with mock.patch.object(parts, "apply_keys", side_effect=OSError(5, "cut")), self.assertRaises(OSError):
            self.keys()
        self.keys()
        self.assertEqual(self.keys(), old)

    def test_with_signing_a_file_left_out_revokes_at_once(self) -> None:
        old = self.keys()
        self.put("config/authorized_keys", KEY.format("A", "a"), signed=True)
        self.keys()
        (self.share.root / "config/authorized_keys").unlink()
        manifest = Manifest(1, "required", {})
        with mock.patch.object(Trust, "_manifest", return_value=manifest):
            self.assertEqual(self.keys(required=True), old)


class Sending(Folder):
    def test_a_bundle_asked_for_and_not_made_or_not_copied_stays_asked(self) -> None:
        request, done = self.share.root / "diag/thin1.request", paths.STATE / "diag-request-done"
        request.parent.mkdir()
        request.touch()
        (paths.STATE / "diag").mkdir()
        with mock.patch.object(run.bundle, "collect", side_effect=OSError("full")):
            run.diagnostics(self.share, "thin1")
        self.assertFalse(done.exists())
        waiting = paths.STATE / "diag/a.tar.gz"
        waiting.touch()
        (self.share.root / "diag/a.tar.gz/x").mkdir(parents=True)  # the copy fails
        with mock.patch.object(run.bundle, "collect"):
            run.diagnostics(self.share, "thin1")
            self.assertTrue(waiting.exists() and done.exists())
            (self.share.root / "diag/a.tar.gz/x").rmdir()
            (self.share.root / "diag/a.tar.gz").rmdir()
            run.diagnostics(self.share, "thin1")
        self.assertTrue(
            (self.share.root / "diag/a.tar.gz").is_file() and (paths.STATE / "diag/sent/a.tar.gz").is_file()
        )

    def test_the_log_of_a_folder_out_of_reach_does_not_grow_for_ever(self) -> None:
        log = paths.LOG / "report.log"
        log.write_text("old\n" * 2000)
        device = mock.Mock(credentials=self.dir / "cred")
        device.settings.get.return_value = "//fs/folder"
        device.credentials.write_text("x")
        with mock.patch.object(run, "Share") as away:
            away.return_value.__enter__.return_value.mounted.return_value = False
            away.return_value.__enter__.return_value.unc = "//fs/folder"
            run.folder(device)
        self.assertEqual(len(log.read_text().splitlines()), 301)

    def test_a_new_device_sends_its_data_before_the_central_settings(self) -> None:
        done: list[str] = []
        device = mock.Mock()
        device.return_value.settings.get.return_value = "off"
        with (
            mock.patch.multiple(
                run,
                statistics=lambda level: done.append(f"stats {level}"),
                folder=mock.DEFAULT,
                updates=mock.DEFAULT,
            ),
            mock.patch.object(run.shell, "code", lambda _run, name, *more: done.append(name)),
            mock.patch.object(paths, "STATUS", self.dir / "out"),
            mock.patch.object(status, "Facts", device),
            mock.patch.object(status, "collect", return_value=""),
            mock.patch.object(run.splash, "check", lambda: done.append("splash")),
            mock.patch.object(conf.Layers, "get", return_value="off"),
        ):
            run.report()
        self.assertEqual(done, ["stats off", "settings.folder", "splash", "stats "])


class Summary(Folder):
    def test_the_time_of_another_time_zone(self) -> None:
        utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 120))
        self.assertEqual(summary.minutes_ago({"UPDATED_UTC": utc, "UPDATED": "2000-01-01 00:00:00"}, NOW), 2)

    def test_rows_and_the_sessions_elsewhere(self) -> None:
        self.assertTrue(summary.row(report("a;", DEFAULT_USER='=x"'), NOW).startswith('"ok";"a";'))
        self.assertIn('"\'=x"""', summary.row(report("a", DEFAULT_USER='=x"'), NOW))
        self.assertIn("NOT UPDATED for 20 min", summary.row(report("a"), NOW + 1200))
        (self.share.root / "status").mkdir()
        for name, user in (("me", "x"), ("pc2", "DOM\\Mario@d.test"), ("pc3", "")):
            lines = report(name, SESSION=f"active ({user})" if user else "none").items()
            (self.share.root / f"status/{name}.txt").write_text("".join(f"{k}={v}\n" for k, v in lines))
        for after, found in ((0, "mario|pc2|10.0.0.2\n"), (660, "")):
            with (
                self.subTest(after=after),
                mock.patch.object(summary.time, "time", return_value=NOW + after),
            ):
                summary.write(self.share, "HOSTNAME=me\n")
                self.assertEqual(elsewhere.LISTED.read_text(), found)

    def test_rewritten_only_when_old_or_the_own_line_changed(self) -> None:
        (self.share.root / "status").mkdir()
        target, own = self.share.root / "status/SUMMARY.csv", self.share.root / "status/thin1.txt"
        # (updated now: an old line says for how many minutes, which changes by itself)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        text = f"HOSTNAME=thin1\nCENTRAL_CONFIG=in line 2026-01-01 10:00\nUPDATED={now}\n"
        own.write_text(text)
        summary.write(self.share, text)
        written = target.read_text(encoding="utf-8-sig")
        summary.write(self.share, text.replace("line 2026-01-01 10:00", "line 2026-01-01 10:05"))
        self.assertEqual(target.read_text(encoding="utf-8-sig"), written)
        own.write_text(text + "SESSION=active (u)\n")
        summary.write(self.share, own.read_text())
        self.assertNotEqual(target.read_text(encoding="utf-8-sig"), written)
        os.utime(target, (0, 0))
        summary.write(self.share, text)
        self.assertGreater(target.stat().st_mtime, 0)


class Hostile(Folder):
    """Who can write in the folder puts there whatever they like."""

    def setUp(self) -> None:
        super().setUp()
        # a read that waits for ever ends the test
        signal.signal(signal.SIGALRM, lambda *_: self.fail("the read did not end"))
        signal.alarm(20)
        self.addCleanup(signal.alarm, 0)

    def huge(self, name: str, start: str) -> None:
        self.put(name, start)
        os.truncate(self.share.root / name, 100 << 20)

    def test_a_huge_or_strange_status_of_another_device_is_left_out(self) -> None:
        self.put("status/PC1.txt", "HOSTNAME=PC1\n")
        self.huge("status/evil.txt", "HOSTNAME=evil\n")
        os.mkfifo(self.share.root / "status/pipe.txt")
        (self.share.root / "status/folder.txt").mkdir()
        self.huge("status/SUMMARY.csv", "old\n")
        with mock.patch.object(share.Share, "put", lambda _, source, name: shutil.copy(source, self.share.root / name)):
            summary.write(self.share, "HOSTNAME=PC1\n")
        written = (self.share.root / "status/SUMMARY.csv").read_text(encoding="utf-8-sig")
        self.assertEqual([line.split(";")[1] for line in written.splitlines()[1:]], ['"PC1"'])

    def test_a_huge_file_of_the_settings_is_not_taken(self) -> None:
        self.huge("config/common.conf", "A=1\n")
        os.mkfifo(self.share.root / "config/pipe.conf")
        self.assertIsNone(self.share.take("config/common.conf"))
        self.assertIsNone(self.share.take("config/pipe.conf"))

    def test_a_huge_index_or_signature_of_the_updates_is_no_answer(self) -> None:
        for name in ("LATEST.txt", "LATEST.txt.sig", "NOTICE.txt"):
            self.huge(name, "version=9\n")
            with self.assertRaises(source.Silent):
                source.Folder(self.share.root).get(name, self.dir / "copy")
            self.assertFalse((self.dir / "copy").exists())

    def test_a_step_that_breaks_does_not_stop_the_others(self) -> None:
        done: list[str] = []
        with (
            mock.patch.object(run, "folder", mock.Mock(side_effect=KeyError("HOSTNAME"))),
            mock.patch.object(run, "updates", mock.Mock(side_effect=ValueError("strange"))),
            mock.patch.object(run, "statistics", lambda level: done.append("statistics")),
            mock.patch.object(run.status, "Facts", mock.Mock(return_value=mock.Mock(settings=conf.Layers(())))),
            mock.patch.object(run.status, "collect", mock.Mock(return_value="")),
            mock.patch.object(paths, "STATUS", self.dir / "status"),
            mock.patch.object(run.shell, "code"),
            mock.patch.object(run.scripts, "start"),
            mock.patch.object(run.splash, "check", lambda: done.append("splash")),
            mock.patch.object(run.device, "updating", return_value=None),
        ):
            run.report()
        self.assertEqual(done[-2:], ["splash", "statistics"])
        self.assertIn("management folder failed", self.events())
