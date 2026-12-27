"""The last places a wrong line went unseen: a step cut in between, a run that must not be repeated, an exit code."""

import asyncio
import contextlib
import io
import os
import stat
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from otr import apply, kerberos, schedule, scripts
from otr.net import vpn, wifi
from otr.report import parts, run, trust
from otr.usb import eject, mount, stick
from recorder import Commands, settings
from test_report import Folder


class Room(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.said: list[str] = []
        self.patch((apply.events, "event", self.said.append))

    def patch(self, *replaced: tuple[object, str, object]) -> None:
        fakes.patch_all(self, replaced)


class System(Room):
    def test_a_time_zone_cut_in_between_is_finished(self) -> None:
        zones = self.room / "zones"
        zones.mkdir()
        (zones / "Europe").write_text("z")
        (self.room / ".localtime.new").symlink_to("old")
        self.patch((apply, "ETC", self.room), (apply.paths, "ZONES", zones))
        apply.time_zone(apply.Run(settings({"TIMEZONE": "Europe"}), True))
        self.assertEqual((self.room / "localtime").readlink(), zones / "Europe")

    def test_the_files_of_the_certificate_sign_in_are_the_account_s_alone(self) -> None:
        (self.room / "ca").mkdir()
        (self.room / "ca/a.crt").write_text("-----BEGIN CERTIFICATE-----\n")

        async def found(*_: object) -> list[str]:
            return ["dc"]

        self.patch((kerberos.paths, "ETC", self.room), (kerberos, "_controllers", found))
        before = os.umask(0)
        self.addCleanup(os.umask, before)
        self.assertTrue(asyncio.run(kerberos.card_kerberos(settings({"DOMAIN": "ex.test"}), self.room)))
        for name in (kerberos.paths.SIGNIN_CA, kerberos.paths.SIGNIN_KRB5):
            self.assertEqual(stat.S_IMODE((self.room / name).stat().st_mode), 0o600, name)

    def test_the_alarm_taken_back_as_empty_is_removed(self) -> None:
        rtc = self.room / "rtc"
        rtc.write_text("5")
        self.patch((schedule, "RTC", rtc), (schedule, "ALARM_FAILED", self.room / "failed"))
        with mock.patch.object(schedule.files, "read", side_effect=["5", ""]):
            schedule.set_alarm(None, lambda: False)
        self.assertEqual(self.said, ["scheduled power on removed"])


class Script(Room):
    def test_one_that_cannot_be_looked_at_is_refused_and_said(self) -> None:
        self.patch((scripts.paths, "STATE", self.room), (scripts, "find", mock.Mock(side_effect=OSError("gone"))))
        self.assertIsNone(scripts._located("start", "a"))
        self.assertIn("REFUSED, gone", self.said[0])

    def test_the_shell_reads_it_from_its_start(self) -> None:
        path = self.room / "a.sh"
        path.write_text("#!/bin/sh\necho hello\n")
        read: list[bytes] = []
        self.patch(
            (scripts, "_shell", lambda source, *_: read.append(source.read())),
            (scripts.pwd, "getpwnam", lambda _: mock.Mock(pw_uid=0, pw_name="root", pw_dir="/")),
            (scripts, "_wait", lambda *_: (0, False, b"")),
            (scripts, "_remember", lambda *_: None),
        )
        scripts._execute(path, scripts.Asked("start", "a", "", "", ""))
        self.assertEqual(read, [path.read_bytes()])


class Usb(Room):
    def test_a_disk_goes_out_only_with_all_its_parts_free(self) -> None:
        block = self.room / "block"
        for disk in ("sda", "sdb"):
            (block / disk / "device").mkdir(parents=True)
        parts_of = [("sda1", "/media/a"), ("sda2", "/media/b"), ("sdb1", "/media/c")]
        self.patch(
            (eject.hardware, "SYS", self.room),
            (eject.disks, "system_blocks", lambda: set()),
            (eject, "mounted", lambda: parts_of),
            (eject, "unmount", lambda where: where != "/media/a"),
        )
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(eject.main(), 0)
        self.assertEqual(
            self.said,
            [
                "USB storage sda1 still in use (a): not removed",
                "USB storage sda2 removed safely (b)",
                "USB storage sdb1 removed safely (c)",
            ],
        )
        self.assertEqual([(block / d / "device/delete").exists() for d in ("sda", "sdb")], [False, True])

    def test_a_blkid_with_nothing_to_say_is_an_answer(self) -> None:
        self.patch((mount.shell, "run", Commands({"blkid": (2, "")})))
        self.assertEqual(mount.tag(Path("/dev/sda1"), "LABEL"), "")
        self.assertEqual(self.said, [])

    def test_disks_that_cannot_be_read_have_their_own_code(self) -> None:
        self.patch((stick.disks, "read", lambda: None))
        with self.assertRaises(stick.Refused) as why:
            stick.usb_disks()
        self.assertEqual(why.exception.code, 3)

    def test_the_bytes_are_on_the_stick_before_the_sync(self) -> None:
        node = self.room / "node"
        node.write_bytes(b"....")
        seen: list[bytes] = []
        self.patch((stick.os, "fsync", lambda _: seen.append(node.read_bytes())))
        stick._put(str(node), b"ab")
        self.assertEqual(seen, [b"ab.."])


class Network(Room):
    def test_the_dns_goes_back_when_openvpn_gives_words_of_its_own_and_no_setting_is_read(self) -> None:
        turned: list[bool] = []
        self.patch(
            (vpn.os, "getuid", lambda: 1),
            (vpn.conf, "for_a_program", lambda: None),
            (vpn.openvpn, "turned", lambda _s, up, _e: turned.append(up)),
        )
        self.assertEqual(vpn.main(["openvpn-down", "tun0", "1500"]), 1)
        self.assertEqual(turned, [False])

    def test_a_wifi_already_written_is_done(self) -> None:
        written = mock.Mock()
        written.read.return_value = "same"
        written.unreadable.return_value = False
        self.patch(
            (wifi.conf, "Layers", mock.Mock()),
            (wifi, "Device", mock.Mock()),
            (wifi, "known", list),
            (wifi, "configuration", lambda *_: (["b"], False)),
            (wifi, "OWN", mock.Mock(unreadable=lambda: False)),
            (wifi, "WIFI", written),
            (wifi, "wpa", lambda *_: "same"),
        )
        self.assertTrue(wifi._update({}, force=True))
        written.keep.assert_not_called()


class Parts(Folder):
    def test_renamed_with_only_one_of_the_old_files(self) -> None:
        (self.share.root / "status").mkdir()
        (self.share.root / "status/old.txt").write_text("x")
        (self.dir / "state/share-name").write_text("old\n")
        status = self.dir / "status.txt"
        status.write_text("HOSTNAME=new\n")
        fakes.patch_all(self, [(run.paths, "STATUS", status)])
        run.send(self.share, "f", "new", self.dir / "log/report.log")
        self.assertEqual(min(f.name for f in (self.share.root / "status").iterdir()), "new.txt")

    def test_a_language_refused_again_is_said_again_and_a_new_one_taken(self) -> None:
        fakes.patch_all(self, [(parts.paths, "HOME", self.dir / "home"), (parts.texts, "check", lambda *_: [])])
        copy, target = self.dir / "copy", self.dir / "it.txt"
        made = mock.Mock(site_signed=lambda *_: False)
        for text in ("A=1\n", "A=2\n"):
            copy.write_text(text)
            parts.language(made, "it", copy, target)
            self.assertEqual(target.read_text(), text)
        for turn in ("bad", "good", "bad"):
            refused = parts.texts.Unfit("no") if turn == "bad" else None
            with mock.patch.object(parts.texts, "check", side_effect=refused, return_value=[]):
                parts.language(made, "it", copy, target)
        self.assertEqual(self.events().count("refused: no"), 2)

    def test_an_authority_the_manifest_lists_and_the_folder_lacks(self) -> None:
        manifest = trust.Manifest(1, "required", {"config/ca/a.crt": "0", "config/other": "0"})
        made = mock.Mock(mode=trust.Mode.MANIFEST, share=self.share, manifest=manifest, gone_keep=lambda _: True)
        self.assertEqual(parts._authorities(made), ([], True))
        self.put("config/ca/b.crt", "x")
        made.manifest, made.gone_keep = None, lambda _: False
        made.fetch = lambda _: None
        self.assertEqual(parts._authorities(made), ([], True))

    def test_keys_that_are_taken_are_not_said_missing(self) -> None:
        said: list[str] = []
        fakes.patch_all(self, [(parts, "say_once", lambda _k, text: said.append(text)), (parts.shell, "done", print)])
        fakes.patch_all(self, [(parts, "apply_keys", lambda *_: None)])
        (self.dir / "etc/authorized_keys").write_text("x\n")
        self.put("config/authorized_keys", "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIKeyA a\n")
        parts.ssh_keys(self.trust())
        self.assertEqual(said, [""])

    def test_signing_without_a_manifest_holds_nothing(self) -> None:
        self.assertEqual(self.trust().mode, trust.Mode.FREE)
        self.assertNotIn("no valid manifest", self.events())


class Report(Room):
    def test_the_folder_of_the_bundles_is_made(self) -> None:
        (self.room / "diag").mkdir()
        (self.room / "diag/a.tar.gz").write_text("z")
        root = self.room / "share"
        root.mkdir()
        self.patch((run.paths, "STATE", self.room), (run.bundle, "keep_newest", lambda _: None))
        share: Any = mock.Mock(root=root, has=lambda _: False, put=lambda *_: (root / "diag").is_dir())
        run.diagnostics(share, "pc")
        self.assertTrue((self.room / "diag/sent/a.tar.gz").exists())

    def test_a_status_that_cannot_be_read_still_gives_the_summary_its_own(self) -> None:
        given: list[str] = []
        status = self.room / "status"
        status.write_text("HOSTNAME=pc\n")
        self.patch(
            (run.paths, "STATUS", status),
            (run, "send", lambda *_: None),
            (run, "diagnostics", lambda *_: None),
            (run, "configuration", lambda *_: None),
            (run.summary, "write", lambda _s, own: given.append(own)),
        )
        facts = mock.Mock(settings=settings({"UPDATE_FROM": "off"}))
        run.exchange(mock.Mock(), "f", facts, self.room / "log")
        self.assertEqual(given, ["HOSTNAME=pc\n"])

    def test_no_updates_takes_both_bands_away(self) -> None:
        bands = [self.room / "newer", self.room / "notice"]
        for band in bands:
            band.write_text("x")
        self.patch((run.paths, "NEWER", bands[0]), (run.paths, "NOTICE", bands[1]), (run.work, "say", print))
        with contextlib.redirect_stdout(io.StringIO()):
            run.updates("off")
        self.assertEqual([b.exists() for b in bands], [False, False])


if __name__ == "__main__":
    unittest.main()
