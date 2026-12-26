"""The report of the device: what it takes from the management folder and what it puts there."""

import contextlib
import hashlib
import os
import shutil
import signal
import socket
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import fakes
from otr import conf, elsewhere, files, hardware, paths
from otr.report import about, machine, parts, pictures, run, session, share, status, summary
from otr.report.share import Share
from otr.report.trust import Manifest, Mode, Refused, Trust, parse_manifest, says
from otr.net import ports
from otr.updates import source

SHA = "a" * 64
KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIKey{} {}"
NOW = time.mktime((2026, 1, 1, 12, 0, 0, 0, 0, -1))


class Folder(unittest.TestCase):
    """A device and a management folder that is a directory; a file signed with the key of the site has a .sig next to
    it."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name)
        for name in ("state", "etc", "log", "share/config"):
            (self.dir / name).mkdir(parents=True)
        patched = (
            mock.patch.object(paths, "STATE", self.dir / "state"),
            mock.patch.object(elsewhere, "LISTED", self.dir / "elsewhere"),
            mock.patch.object(paths, "ETC", self.dir / "etc"),
            mock.patch.object(paths, "LOG", self.dir / "log"),
            mock.patch.object(paths, "EVENTS", self.dir / "ev"),
            mock.patch.object(Trust, "signed_by_site", lambda _self, copy: Path(f"{copy}.sig").exists()),
        )
        for p in patched:
            p.start()
            self.addCleanup(p.stop)
        self.share = Share("//fs/folder", "", self.dir / "report.log")
        self.share.root, self.share.private = self.dir / "share", tempfile.TemporaryDirectory()
        self.addCleanup(self.share.private.cleanup)

    def put(self, name: str, text: str, *, signed: bool = False) -> None:
        file = self.share.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode("utf-8", "surrogateescape"))
        Path(f"{file}.sig").unlink(missing_ok=True)
        if signed:
            Path(f"{file}.sig").write_text("signed")

    def trust(self, *, required: bool = False) -> Trust:
        layer = self.dir / "conf"
        layer.write_text("CONFIG_SIGNED=required\n" if required else "")
        return Trust(self.share, conf.Layers((layer,)))

    def state(self, name: str) -> str | None:
        file = paths.STATE / name
        return files.read(file)

    def events(self) -> str:
        return paths.EVENTS.read_text() if paths.EVENTS.exists() else ""


class AtBoot(Folder):
    def test_nothing_is_mounted_before_the_server_answers(self) -> None:
        # a mount with no network yet is an error of the kernel in the journal of every start
        answers = ["silent", "silent", "open"]
        asked: list[int] = []
        with (
            mock.patch.object(Share, "mounted", return_value=False),
            mock.patch.object(Share, "_mount", lambda _: asked.append(len(answers))),
            mock.patch.object(ports, "knock", lambda *_: answers.pop(0)),
            mock.patch.object(hardware, "read", return_value="20 1"),
            mock.patch.object(time, "sleep"),
            mock.patch.object(share, "MOUNT", self.dir / "mnt"),
            mock.patch.object(tempfile, "TemporaryDirectory"),
            mock.patch("subprocess.run"),
        ):
            with Share("//fs/folder", "", self.dir / "report.log"):
                pass
        self.assertEqual(asked, [0])


class LeftMounted(Folder):
    def test_a_folder_left_mounted_by_a_run_that_was_killed_is_mounted_anew(self) -> None:
        # it may be the folder of before MGMT_SHARE changed
        done: list[str] = []
        state = [True]

        def succeeds(*command: object) -> bool:
            if command[0] == "umount":
                state[0] = False
                done.append("umount")
            return True

        with (
            mock.patch.object(Share, "mounted", lambda _: state[0]),
            mock.patch.object(Share, "_mount", lambda self: done.append(f"mount {self.unc}")),
            mock.patch.object(share.shell, "succeeds", succeeds),
            mock.patch.object(hardware, "read", return_value="9000 1"),
            mock.patch.object(share, "MOUNT", self.dir / "mnt"),
            mock.patch.object(tempfile, "TemporaryDirectory"),
        ):
            with Share("//fs/new", "", self.dir / "report.log"):
                pass
        self.assertEqual(done[:2], ["umount", "mount //fs/new"])
        self.assertEqual((self.dir / "mnt").stat().st_mode & 0o777, 0o700)  # what the folder holds is for root


class Manifests(unittest.TestCase):
    GOOD = f"# c\r\nFORMAT=1\r\nSERIAL=007\r\nCONFIG_SIGNED=required\r\nFILE {SHA} config/common.conf\r\n"

    def test_read(self) -> None:
        self.assertEqual(parse_manifest(self.GOOD), Manifest(7, "required", {"config/common.conf": SHA}))

    def test_refused(self) -> None:
        head = "FORMAT=1\nSERIAL=1\nCONFIG_SIGNED=off\n"
        for text, wrong in (
            ("\ufeff" + self.GOOD, "line 1 not understood"),
            (head + "rm -rf /\n", "line 4 not understood"),
            (head + f"FILE {SHA} config/../x\n", "line 4"),
            (head + f"FILE {SHA} /etc/passwd\n", "line 4"),
            ("SERIAL=1\n", "format missing"),
            ("FORMAT=1\nSERIAL=x\n", "SERIAL"),
            ("FORMAT=1\nSERIAL=1\nCONFIG_SIGNED=no\n", "CONFIG_SIGNED"),
        ):
            with self.assertRaisesRegex(Refused, wrong):
                parse_manifest(text)


class Trusting(Folder):
    def test_free_takes_everything(self) -> None:
        self.put("config/common.conf", "A=1\n")
        trust = self.trust()
        self.assertEqual((trust.mode, trust.fetch("config/common.conf") is not None), (Mode.FREE, True))

    def test_signing_required_takes_signed_only_and_says_it_once(self) -> None:
        self.put("config/common.conf", "A=1\n")
        for _ in range(2):
            self.assertIsNone(self.trust(required=True).fetch("config/common.conf"))
        self.assertEqual(self.events().count("config/common.conf is not signed with the site key: not taken"), 1)
        self.put("config/common.conf", "A=1\n", signed=True)
        self.assertIsNotNone(self.trust(required=True).fetch("config/common.conf"))

    def test_signing_asked_for_by_hand_in_small_letters(self) -> None:
        said = paths.STATE / "central-common.conf"
        for text, asked in (
            ("\ufeffconfig_signed = Required\r\n", True),
            ("CONFIG_SIGNED=required\nconfig_signed=\n", False),
        ):
            said.write_text(text, encoding="utf-8")
            self.assertEqual(says(said, "required"), asked)

    def test_a_manifest_too_large_or_unreadable_is_not_taken(self) -> None:
        self.put("config/MANIFEST.conf", "#" * (1024 * 1024 + 1), signed=True)
        self.assertEqual(self.trust(required=True).mode, Mode.SIG)
        self.assertIn("not taken: larger than 1 MB", self.events())

    def test_the_copy_is_private_and_is_what_is_used(self) -> None:
        self.put("config/x", "a", signed=True)
        copy = self.share.take("config/x")
        self.put("config/x", "b")
        self.assertEqual((copy.read_text(), Path(f"{copy}.sig").read_text()), ("a", "signed"))
        self.assertIsNone(self.share.take("config/none"))

    def test_a_link_in_the_folder_is_copied_as_a_file_and_judged_by_its_content(self) -> None:
        self.put("config/real", "a", signed=True)
        (self.dir / "share/config/link").symlink_to("real")
        copy = self.share.take("config/link")
        self.assertEqual((copy.is_symlink(), copy.read_text()), (False, "a"))
        self.assertIsNone(self.trust(required=True).fetch("config/link"))


def png(width: int, height: int, fill: str = "") -> str:
    """The head of a PNG of that size (what is checked of it), FILL after it."""
    head = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + width.to_bytes(4, "big") + height.to_bytes(4, "big")
    return head.decode("utf-8", "surrogateescape") + fill


class Pictures(Folder):
    def sync(self, *, required: bool = False) -> None:
        pictures.sync(self.trust(required=required), "thin1")

    def used(self, name: str = "logo") -> str | None:
        return self.state(f"branding/{name}.png")

    def test_the_picture_of_the_device_wins_and_gone_is_the_image_s_again(self) -> None:
        self.put("config/branding/logo.png", png(200, 80, "common"))
        self.sync()
        self.assertEqual(
            (self.used(), self.state("branding/source")), (png(200, 80, "common"), "logo=common\nsplash=image\n")
        )
        self.put("config/branding/thin1/logo.png", png(100, 40))
        self.sync()
        self.assertEqual(self.used(), png(100, 40))
        (self.share.root / "config/branding/logo.png").unlink()
        (self.share.root / "config/branding/thin1/logo.png").unlink()
        self.sync()
        self.assertEqual((self.used(), self.state("branding/source")), (None, "logo=image\nsplash=image\n"))
        self.assertIn("logo removed from the management folder", self.events())

    def test_too_large_or_no_picture_keeps_the_one_in_use_and_is_said_once(self) -> None:
        self.put("config/branding/logo.png", png(200, 80))
        self.sync()
        for wrong in (png(401, 80), "not a picture"):
            with self.subTest(wrong[-3:]):
                self.put("config/branding/logo.png", wrong)
                self.sync()
                self.sync()
                self.assertEqual(
                    (self.used(), self.state("branding/source")), (png(200, 80), "logo=common\nsplash=image\n")
                )
        self.assertEqual(self.events().count("logo of the management folder REJECTED (common): not a PNG"), 2)

    def test_signing_required_takes_a_signed_picture_only(self) -> None:
        self.put("config/branding/logo.png", png(1, 1))
        self.sync(required=True)
        self.assertIsNone(self.used())
        self.assertIn("REJECTED (common): is not signed with the site key", self.events())
        self.put("config/branding/logo.png", png(1, 1), signed=True)
        self.sync(required=True)
        self.assertEqual(self.used(), png(1, 1))

    def test_with_a_manifest_only_the_listed_file_and_a_listed_one_missing_stays(self) -> None:
        listed = hashlib.sha256(files.to_bytes(png(1, 1, "a"))).hexdigest()
        self.put(
            "config/MANIFEST.conf",
            f"FORMAT=1\nSERIAL=1\nCONFIG_SIGNED=required\nFILE {listed} config/branding/logo.png\n",
            signed=True,
        )
        self.put("config/branding/logo.png", png(1, 1, "b"))
        self.sync(required=True)
        self.assertIsNone(self.used())
        self.assertIn("is not the file the signed manifest lists", self.events())
        self.put("config/branding/logo.png", png(1, 1, "a"))
        self.sync(required=True)
        (self.share.root / "config/branding/logo.png").unlink()
        self.sync(required=True)
        self.assertEqual(self.used(), png(1, 1, "a"))


class Settings(Folder):
    def settings(self) -> None:
        parts.settings(self.trust(), "thin1", "username=Sales\n", conf.Layers(()))

    def test_the_group_of_the_account_and_the_files_kept_for_root(self) -> None:
        self.put("config/common.conf", "BROKER=b\n")
        self.put("config/groups/sales/_group.conf", "LANGUAGE=xx\n")
        self.settings()
        self.assertEqual(
            (self.state("central-group.conf"), self.state("central-group-name")), ("LANGUAGE=xx\n", "sales\n")
        )
        self.assertEqual(self.state("central-keys"), "BROKER\nLANGUAGE\n")
        self.assertEqual((paths.STATE / "central-common.conf").stat().st_mode & 0o777, 0o600)
        self.assertIn("language xx of the central settings: no file on this device", self.events())

    def test_the_file_of_this_device_gone_keeps_its_last_settings(self) -> None:
        (paths.STATE / "central-host.conf").write_text("DEFAULT_USER=mario\n")
        self.settings()
        self.settings()
        self.assertEqual(self.state("central-host.conf"), "DEFAULT_USER=mario\n")
        self.assertEqual(self.events().count("its last settings kept"), 1)


class Languages(Folder):
    def setUp(self) -> None:
        super().setUp()
        image = self.dir / "image/lang"
        image.mkdir(parents=True)
        (image / "en.txt").write_text("LANG_NAME = English\n")
        (image / "fr.txt").write_text("LANG_NAME = Francais\n")
        p = mock.patch.object(paths, "HOME", self.dir / "image")
        p.start()
        self.addCleanup(p.stop)

    def own(self) -> list[str]:
        return sorted(p.name for p in (paths.STATE / "lang").glob("*"))

    def test_taken_without_cr_and_bom_an_image_language_only_signed(self) -> None:
        self.put("config/lang/eo.txt", "\ufeffLANG_NAME = Esperanto\r\n")
        self.put("config/lang/fr.txt", "LANG_NAME = Changed\n")
        self.put("config/lang/en.txt", "x\n")
        self.put("config/lang/EVIL.txt", "x\n")
        parts.languages(self.trust())
        self.assertEqual(self.own(), ["eo.txt"])
        self.assertEqual((paths.STATE / "lang/eo.txt").read_bytes(), b"LANG_NAME = Esperanto\n")
        self.assertIn("language eo from the management folder (not signed)", self.events())
        self.assertIn("language fr: a language of the image is replaced only by a signed file", self.events())
        self.put("config/lang/fr.txt", "LANG_NAME = Changed\n", signed=True)
        parts.languages(self.trust())
        self.assertEqual(self.own(), ["eo.txt", "fr.txt"])

    def test_refused_by_the_check_and_gone(self) -> None:
        self.put("config/lang/eo.txt", "LANG_NAME = E\n")
        parts.languages(self.trust())
        (self.share.root / "config/lang/eo.txt").unlink()
        parts.languages(self.trust(required=True))
        self.assertEqual(self.own(), ["eo.txt"])  # signing on: only a signed manifest removes it
        (paths.STATE / "signed.required").unlink()
        parts.languages(self.trust())
        self.assertEqual(self.own(), [])
        self.put("config/lang/pt.txt", "LANG_NAME = P\nx\n")
        parts.languages(self.trust())
        self.assertIn("language pt from the management folder refused: line 2 is not key = text\n", self.events())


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


def report(name: str, **values: str) -> dict[str, str]:
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(NOW))
    return {"HOSTNAME": name, "IP": "10.0.0.2/24", "UPDATED": stamp, **values}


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


class Status(unittest.TestCase):
    def kiosk(self, name: str, text: str) -> about.Facts:
        """In a session whose kiosk left TEXT in the file NAME."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        (Path(folder.name) / name).write_text(text)
        fakes.patch_all(
            self,
            (
                (paths, "KIOSK_RUN", Path(folder.name)),
                (about.device, "session", lambda: "mario"),
                (session.shell, "output", lambda *_, **__: ""),
            ),
        )
        return about.Facts()

    def test_the_quality_from_numbers_only(self) -> None:
        for text, said in (
            ("10 5000 0 25000 0 5\nmore\n", "50.0 ms 40 kbit/s"),
            ("5 x[$(touch /tmp/q)] 1 1 1 1 1", None),
            ("0 0 0 0 0 0", None),
            ("1 2", None),
        ):
            with self.subTest(text):
                self.assertEqual(session.quality(self.kiosk(paths.SESSION_QUALITY, text)), said)

    def test_the_computer_the_broker_chose_and_the_layout_of_x(self) -> None:
        for name, read, text, said in (
            (paths.SESSION_SERVER, session.session_server, "192.0.2.7:3389\n", "192.0.2.7"),
            (paths.SESSION_SERVER, session.session_server, "$(reboot):3389\n", None),
            (paths.KEYBOARD, status.keyboard_of_x, "it\n", "it"),
            (paths.KEYBOARD, status.keyboard_of_x, "It; reboot\n", None),
        ):
            with self.subTest(text):
                self.assertEqual(read(self.kiosk(name, text)), said)

    def test_the_transport_in_use_is_the_one_freerdp_says(self) -> None:
        for line, said in (("0 0 0 9 0 5 1\n", "udp"), ("7 700 100 9 0 30 0\n", "tcp"), ("", "tcp")):
            facts = mock.Mock(in_session=True, settings={"TRANSPORT": "auto"}, kiosk=lambda *_, line=line: line)
            with self.subTest(line):
                self.assertEqual(session.transport(facts), f"auto (in use: {said})")

    def test_through_a_gateway_the_computer_is_told_by_its_name(self) -> None:
        for line, said in (("pc1.example.test:3389\n", "pc1.example.test"), ("$(id):3389\n", None)):
            facts = mock.Mock(in_session=True, kiosk=lambda *_, line=line: line)
            with self.subTest(line):
                self.assertEqual(session.session_server(facts), said)

    def test_the_sign_in_with_a_pin(self) -> None:
        """Who is enrolled: the id, the kind and the user."""
        said = "tpm=yes\nfails=3\nperson=p1 cert PESA-1 2026-12-01T10:00\nperson=p2 password ROSSI 2026-12-02T10:00\n"
        given = mock.Mock(signin=said)
        self.assertEqual((status.signin_field("tpm")(given), status.signin_field("fails")(given)), ("yes", "3"))
        self.assertEqual(status.signin_people(given), "p1:cert:PESA-1 p2:password:ROSSI")

    def test_the_last_runs_of_the_scripts(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        (Path(folder.name) / "scripts-last").write_text("end=b|124|2027-03-01T10:00\nstart=a|0|2027-03-01T09:00\n")
        fakes.patch_all(self, ((paths, "STATE", Path(folder.name)),))
        found = {key: read(mock.Mock()) for key, read in status.VALUES if key.startswith("SCRIPT_")}
        self.assertEqual(
            found,
            {
                "SCRIPT_START": "a|0|2027-03-01T09:00",
                "SCRIPT_SESSION": None,
                "SCRIPT_END": "b|124|2027-03-01T10:00",
                "SCRIPT_JOB": None,
            },
        )

    def test_a_name_from_outside_adds_no_line(self) -> None:
        self.assertEqual(status.line("USB", "a\nSOFTWARE=fake\x7f"), "USB=aSOFTWARE=fake")

    def test_the_updates_of_the_system(self) -> None:
        log = (
            "2026-01-02 03:00:00,1 INFO Starting unattended upgrades script\n"
            "2026-01-02 03:00:01,1 INFO Packages that will be upgraded: a b\n"
            "2026-01-03 03:00:00,1 INFO Starting unattended upgrades script\n"
            "2026-01-04 03:00:00,1 INFO Starting unattended upgrades script\ndry-run\n"
        )
        self.assertEqual(about.unattended(log), ("2026-01-03 03:00:00", "2026-01-02 03:00:00 (2 packages)"))

    def test_the_address_of_the_default_route_when_the_main_adapter_has_none(self) -> None:
        with (
            mock.patch.object(about.hardware, "network", return_value=mock.Mock(main="eth0")),
            mock.patch.object(about.hardware, "route", return_value=("10.0.0.1", "eth1")),
            mock.patch.object(about.net, "address", {"eth1": "10.0.0.5/24"}.get),
        ):
            device = about.Facts()
        self.assertEqual((device.nic, device.address), ("eth1", "10.0.0.5/24"))

    def test_the_power_recovery_of_a_dell(self) -> None:
        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.object(machine, "DELL", Path(folder) / "attributes"),
            mock.patch("otr.shell.succeeds") as modprobe,
        ):
            dell, other = (mock.Mock(model=mock.Mock(vendor=v)) for v in ("Dell Inc.", "Other"))
            self.assertIsNone(machine.ac_recovery(other))
            modprobe.assert_not_called()
            self.assertIsNone(machine.ac_recovery(dell))
            modprobe.assert_called_once_with("modprobe", "-q", "dell-wmi-sysman")
            (machine.DELL / "AcPwrRcvry").mkdir(parents=True)
            (machine.DELL / "AcPwrRcvry/current_value").write_text("Off\n")
            self.assertEqual(machine.ac_recovery(dell), "Off\n")
            (machine.DELL / "DeepSleepCtrl").mkdir()
            (machine.DELL / "DeepSleepCtrl/current_value").write_text("S4AndS5\n")
            sent = dict(status.VALUES)
            for key, expected in (("FW_AC_RECOVERY", "Off"), ("FW_DEEP_SLEEP", "S4AndS5")):
                self.assertEqual(status.line(key, sent[key](dell)), f"{key}={expected}")


class Gone(Folder):
    """A file that is gone from the folder, and a folder that does not answer: each thing, each way of signing."""

    THINGS = (
        ("settings", "config/common.conf", "central-common.conf", "BROKER=b\n"),
        ("jobs", "config/jobs.conf", "jobs.conf", "a|09:00|daily||update|*|0|\n"),
        ("language", "config/lang/eo.txt", "lang/eo.txt", "LANG_NAME = E\n"),
        ("certificate", "config/ca/x.crt", "../etc/ca/mgmt-x.crt", "certificate"),
        ("picture", "config/branding/logo.png", "branding/logo.png", png(1, 1)),
        ("SSH keys", "config/authorized_keys", "../etc/authorized_keys", KEY.format("A", "a") + "\n"),
    )

    def setUp(self) -> None:
        super().setUp()
        (self.dir / "image/lang").mkdir(parents=True)
        fakes.patch_all(
            self,
            (
                (paths, "HOME", self.dir / "image"),
                (parts, "FILE", paths.STATE / "jobs.conf"),
                (parts, "by_the_clock", lambda _: None),
                (parts.shell, "succeeds", lambda *_: True),
                (parts.shell, "done", lambda *_: True),
                (parts.authorities, "install", lambda _: None),
            ),
        )

    def judging(self, mode: str, manifest: Manifest) -> Trust:
        with mock.patch.object(Trust, "_manifest", return_value=manifest if mode in ("listed", "unlisted") else None):
            return self.trust(required=mode != "free")

    def take(self, thing: str, trust: Trust) -> None:
        match thing:
            case "settings":
                parts.settings(trust, "thin1", "", conf.Layers(()))
            case "jobs":
                parts.jobs(trust)
            case "language":
                parts.languages(trust)
            case "certificate":
                parts.certificates(trust)
            case "picture":
                pictures.sync(trust, "thin1")
            case "SSH keys":
                parts.ssh_keys(trust)

    def clean(self) -> None:
        for folder in ("state", "etc", "share/config"):
            shutil.rmtree(self.dir / folder, ignore_errors=True)
            (self.dir / folder).mkdir(parents=True)
        (paths.ETC / "authorized_keys").write_text(KEY.format("Old", "old") + "\n")

    def held(self, thing: str, name: str, device: str, content: str) -> None:
        """The thing on the device, taken from the folder."""
        self.clean()
        self.put(name, content)
        self.take(thing, self.judging("free", Manifest(1, "required", {})))
        self.assertEqual((paths.STATE / device).read_bytes(), files.to_bytes(content))

    def test_gone_from_the_folder(self) -> None:
        for thing, name, device, content in self.THINGS:
            listed = hashlib.sha256(files.to_bytes(content)).hexdigest()
            for mode, kept in (("free", False), ("sig", True), ("listed", True), ("unlisted", False)):
                with self.subTest(thing, mode=mode):
                    self.held(thing, name, device, content)
                    (self.share.root / name).unlink()
                    manifest = Manifest(1, "required", {name: listed} if mode == "listed" else {})
                    self.take(thing, self.judging(mode, manifest))
                    self.take(thing, self.judging(mode, manifest))  # SSH keys with signing off go at the second report
                    now = paths.STATE / device
                    self.assertEqual(now.exists() and now.read_bytes() == files.to_bytes(content), kept)

    def test_a_folder_that_does_not_answer(self) -> None:
        stat, scandir = os.stat, os.scandir

        def silent(real):
            def of(path, *args, **kwargs):
                if str(path).startswith(str(self.share.root / "config")):
                    raise OSError(5, "Input/output error")
                return real(path, *args, **kwargs)

            return of

        for thing, name, device, content in self.THINGS:
            listed = hashlib.sha256(files.to_bytes(content)).hexdigest()
            for mode in ("free", "sig", "listed", "unlisted"):
                with self.subTest(thing, mode=mode):
                    self.held(thing, name, device, content)
                    manifest = Manifest(1, "required", {name: listed} if mode == "listed" else {})
                    # the folder stops answering after the manifest: not at all, or only its listings
                    for stats in (silent(stat), stat, stat):
                        trust = self.judging(mode, manifest)
                        listings = silent(scandir)
                        with (
                            mock.patch("os.stat", stats),
                            mock.patch("os.scandir", listings),
                            mock.patch("glob._StringGlobber.scandir", staticmethod(listings)),  # Path.glob has its own
                            contextlib.suppress(OSError),  # the report says it and goes on
                        ):
                            self.take(thing, trust)
                    self.assertEqual((paths.STATE / device).read_bytes(), files.to_bytes(content))

    def test_a_group_and_the_other_devices_that_cannot_be_listed(self) -> None:
        """Not listed is not empty: the settings of the group stay, and the sessions elsewhere."""
        self.clean()
        self.put("config/groups/sales/thin1.conf", "TITLE=t\n")
        self.put("config/groups/sales/_group.conf", "BROKER=b\n")
        self.put("status/pc2.txt", "HOSTNAME=pc2\n")
        parts.settings(self.trust(), "thin1", "", conf.Layers(()))
        elsewhere.LISTED.write_text("mario|pc2|10.0.0.2\n")
        with mock.patch("os.scandir", side_effect=OSError(5, "Input/output error")):
            for step in (
                lambda: parts.settings(self.trust(), "thin1", "", conf.Layers(())),
                lambda: summary.write(self.share, "HOSTNAME=me\n"),
            ):
                with self.assertRaises(OSError):
                    step()
        self.assertEqual(self.state("central-group.conf"), "BROKER=b\n")
        self.assertEqual(elsewhere.LISTED.read_text(), "mario|pc2|10.0.0.2\n")


class Listings(unittest.TestCase):
    def test_the_folder_is_listed_by_share_names_alone(self) -> None:
        """Path.glob calls a folder it cannot read empty, and "empty" removes things."""
        for file in Path(parts.__file__).parent.glob("*.py"):
            with self.subTest(file.name):
                self.assertNotRegex(file.read_text(), r"share\.root[^\n]*\.(r?glob|iterdir)\(")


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
        with mock.patch.object(status, "VALUES", (("GATEWAY", lambda _: {}["x"]),)):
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
