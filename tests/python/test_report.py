"""The report of the device: what it takes from the management folder and what it puts there."""

import hashlib
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from otr import conf, files, hardware, paths
from otr.net import ports
from otr.report import parts, pictures, share
from otr.report.share import Share
from otr.report.trust import Manifest, Mode, Refused, parse_manifest, says
from recorder import stand_in
from report_room import SHA, Folder, png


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
            Share("//fs/folder", "", self.dir / "report.log"),
        ):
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
            Share("//fs/new", "", self.dir / "report.log"),
        ):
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
        copy = stand_in(self.share.take("config/x"))
        self.put("config/x", "b")
        self.assertEqual((copy.read_text(), Path(f"{copy}.sig").read_text()), ("a", "signed"))
        self.assertIsNone(self.share.take("config/none"))

    def test_a_link_in_the_folder_is_copied_as_a_file_and_judged_by_its_content(self) -> None:
        self.put("config/real", "a", signed=True)
        (self.dir / "share/config/link").symlink_to("real")
        copy = stand_in(self.share.take("config/link"))
        self.assertEqual((copy.is_symlink(), copy.read_text()), (False, "a"))
        self.assertIsNone(self.trust(required=True).fetch("config/link"))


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
