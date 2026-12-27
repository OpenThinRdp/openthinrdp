"""The report of the device: what it takes from the management folder and what it puts there."""

import os
import shutil
import socket
import time
from pathlib import Path
from unittest import mock

import fakes
from otr import conf, elsewhere, paths
from otr.report import parts, pictures, run, status, summary
from report_room import NOW, Folder, png, report


def _missing(_: object) -> str:
    """A value that cannot be read."""
    raise KeyError("x")


class Unchanged(Folder):
    def test_nothing_that_did_not_change_is_written_again(self) -> None:
        """The kiosk draws again when one of these files is written."""
        self.put("config/groups/sales/_group.conf", "LANGUAGE=it\n")
        self.put("config/common.conf", "BROKER=b\n")
        self.put("config/branding/logo.png", png(1, 1))

        def report() -> None:
            trust = self.trust()
            parts.settings(trust, "thin1", "username=sales\n", conf.Layers(()))
            pictures.sync(trust, "thin1")

        report()
        written = [file for file in paths.STATE.rglob("*") if file.is_file()]
        for file in written:
            os.utime(file, (1, 1))
        report()
        self.assertEqual([file.name for file in written if file.stat().st_mtime != 1], [])

    def test_a_failure_is_said_once_until_it_passes(self) -> None:
        def broken() -> None:
            raise OSError(30, "Read-only file system")

        for step in (broken, broken, lambda: None, broken):
            run.attempt("diagnostics", step)
        self.assertEqual(self.events().count("report: diagnostics failed"), 2)
        (self.share.root / "status/thin1.txt").mkdir(parents=True)  # the copy fails
        (self.dir / "mine").write_text("x")
        for _ in range(2):
            self.share.put(self.dir / "mine", "status/thin1.txt")
        self.assertEqual(self.events().count("not written in the management folder"), 1)
        facts = mock.Mock(settings=fakes.layers(), journal_errors=[])
        with mock.patch.object(status, "VALUES", (("GATEWAY", _missing),)):
            for _ in range(2):
                status.collect(facts)
        self.assertEqual(self.events().count("not read"), 1)

    def test_a_clock_ahead(self) -> None:
        """A device whose clock is far ahead is not "ok", and its session blocks nobody."""
        (self.share.root / "status").mkdir()
        self.assertIn("CLOCK WRONG, 43200 min ahead", summary.row(report("a"), NOW - 30 * 86400))
        self.assertTrue(summary.row(report("a"), NOW - 300).startswith('"ok"'))
        for ahead, found in ((300, "mario|pc2|10.0.0.2\n"), (86400, "")):
            stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(NOW + ahead))
            lines = report("pc2", SESSION="active (mario)", UPDATED=stamp).items()
            self.put("status/pc2.txt", "".join(f"{k}={v}\n" for k, v in lines))
            with mock.patch.object(summary.time, "time", return_value=NOW):
                summary.write(self.share, "HOSTNAME=me\n")
            self.assertEqual(elsewhere.LISTED.read_text(), found, ahead)


class CutHalfWay(Folder):
    def test_a_store_of_certificates_cut_half_way_is_made_again(self) -> None:
        (paths.STATE / "central-ca.hash").write_text("before\n")
        certificate = self.dir / "a.crt"
        certificate.write_bytes(b"A")
        with (
            mock.patch.object(parts, "_authorities", return_value=([("a.crt", certificate)], False)),
            mock.patch.object(parts.authorities, "install", side_effect=OSError(5, "cut")),
            self.assertRaises(OSError),
        ):
            parts.certificates(self.trust())
        self.assertFalse((paths.STATE / "central-ca.hash").exists())

    def test_each_device_writes_under_its_own_name_first(self) -> None:
        source, names, real = self.dir / "summary", [], shutil.copyfile
        source.write_text("a\n")

        def copy(origin: Path, target: Path) -> None:
            names.append(Path(target).name)
            real(origin, target)

        with mock.patch.object(shutil, "copyfile", copy):
            self.assertTrue(self.share.put(source, "SUMMARY.csv"))
        self.assertIn(socket.gethostname(), names[0])
