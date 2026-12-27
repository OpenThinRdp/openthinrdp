"""What is taken from the folder and what goes to it: every step of a report, the trust of the files, the mount."""

import stat
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from otr.report import parts, pictures, share, site_scripts, trust
from report_parts_room import Mode
from report_room import Folder


class Mounting(Folder):
    def test_a_mount_that_fails_is_said_in_the_log_not_raised(self) -> None:
        with mock.patch.object(share.subprocess, "run") as ran:
            share.mount("//fs/f", self.dir / "m", "/cred")
        self.assertIs(ran.call_args.kwargs["check"], False)

    def test_a_copy_not_renamed_leaves_nothing(self) -> None:
        source = self.dir / "s"
        source.write_text("x")
        (self.share.root / "d/x").mkdir(parents=True)
        (self.share.root / "d/x/inside").write_text("")
        self.assertFalse(self.share.put(source, "d/x"))
        self.assertEqual([f.name for f in (self.share.root / "d").iterdir()], ["x"])


class Taken(Folder):
    def test_the_file_of_the_device_in_a_group(self) -> None:
        self.put("config/groups/a/pc.conf", "")
        made = mock.Mock(mode=Mode.MANIFEST, share=self.share)
        made.manifest.files = ["config/pc.conf", "config/groups/a/x.conf", "config/groups/a/pc.conf"]
        self.assertEqual(parts.host_file(made, "pc"), "config/groups/a/pc.conf")
        made.manifest.files = ["config/groups/b/pc.conf"]
        self.assertEqual(parts.host_file(made, "pc"), "")
        made.mode = Mode.FREE
        self.assertEqual(parts.host_file(made, "pc"), "config/groups/a/pc.conf")

    def test_the_settings_of_the_scopes(self) -> None:
        state = self.dir / "state"
        lost = state / "central-host.missing"
        target = state / "central-host.conf"
        made = mock.Mock(share=self.share, fetch=lambda n: self.share.root / n, gone_keep=lambda _: False)
        self.put("config/pc.conf", "a=1\n")
        lost.write_text("")
        parts.setting_file(made, "host", "config/pc.conf")
        self.assertEqual((target.read_text(), lost.exists()), ("a=1\n", False))
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
        (self.share.root / "config/pc.conf").unlink()
        for _ in range(2):
            parts.setting_file(made, "host", "config/pc.conf")
        self.assertEqual(self.events().count("no file of this device"), 1)
        parts.setting_file(made, "group", "")
        (state / "central-group.conf").write_text("x")
        parts.setting_file(made, "group", "")
        self.assertFalse((state / "central-group.conf").exists())
        made.gone_keep = lambda _: True
        (state / "central-common.conf").write_text("k")
        parts.setting_file(made, "common", "config/common.conf")
        self.assertTrue((state / "central-common.conf").exists())

    def test_the_jobs_and_the_timer(self) -> None:
        file = self.dir / "state/jobs.conf"
        ran: list[Any] = []  # the jobs given to the clock
        made = mock.Mock(share=self.share, gone_keep=lambda _: False)
        made.fetch = lambda n: (self.share.root / n) if self.share.has(n) else None
        fakes.patch_all(self, [(parts, "FILE", file), (parts, "by_the_clock", ran.append)])
        parts.jobs(made)
        self.assertEqual(ran, [])
        self.put("config/jobs.conf", "j")
        for _ in range(2):
            parts.jobs(made)
        self.assertEqual((len(ran), ran[0].now, stat.S_IMODE(file.stat().st_mode)), (1, True, 0o644))
        (self.share.root / "config/jobs.conf").unlink()
        made.gone_keep = lambda _: True
        parts.jobs(made)
        self.assertTrue(file.exists())
        made.gone_keep = lambda _: False
        parts.jobs(made)
        self.assertEqual((file.exists(), len(ran)), (False, 2))

    def test_a_language(self) -> None:
        image = self.dir / "home/lang"
        image.mkdir(parents=True)
        fakes.patch_all(self, [(parts.paths, "HOME", self.dir / "home")])
        said: list[tuple[str, str]] = []
        signed = [False]
        made = mock.Mock(site_signed=lambda *_: signed[0])
        checked = mock.Mock(return_value=["n1", "n2"])
        fakes.patch_all(self, [(parts, "say_once", lambda *a: said.append(a)), (parts.texts, "check", checked)])
        copy, target = self.dir / "copy", self.dir / "it.txt"
        copy.write_bytes(b"\xef\xbb\xbfA=1\r\n")
        parts.language(made, "it", copy, target)
        self.assertEqual(target.read_bytes(), b"A=1\n")
        self.assertIn("(not signed)", self.events())
        self.assertIn("language it: n1; n2", self.events())
        (image / "it.txt").write_bytes(b"other")
        parts.language(made, "it", copy, target)
        self.assertFalse(target.exists())
        parts.language(made, "it", copy, target)
        self.assertIn("replaced only by a signed file", said[-1][1])
        signed[0] = True
        parts.language(made, "it", copy, target)
        self.assertTrue(target.exists())
        self.assertNotIn("(not signed)\n2", self.events().split("language it from")[-1])
        checked.side_effect = parts.texts.Unfit("bad")
        for _ in range(2):
            parts.language(made, "it", copy, target)
        self.assertEqual((target.exists(), said[-1][1]), (False, "language it from the management folder refused: bad"))

    def test_the_old_form_of_a_language_is_cleared(self) -> None:
        own = self.dir / "state/lang"
        own.mkdir()
        (own / "it.sh").write_text("")
        parts.languages(mock.Mock(share=self.share))
        self.assertEqual(list(own.iterdir()), [])

    def test_a_certificate_gone_that_must_stay(self) -> None:
        made = mock.Mock(mode=Mode.FREE, share=self.share, manifest=None, gone_keep=lambda _: True)
        (self.dir / "etc/ca").mkdir()
        self.assertEqual(parts._authorities(made), ([], False))
        (self.dir / "etc/ca/mgmt-a.crt").write_text("x")
        self.assertEqual(parts._authorities(made), ([], True))


class Pictures(Folder):
    def test_a_width_that_only_looks_small(self) -> None:
        self.assertFalse(pictures.fits(self.png(2**24 + 1, 1), 400, 240))
        self.assertFalse(pictures.fits(self.png(1, 2**24 + 1), 400, 240))

    def png(self, width: int, height: int, size: int = 33) -> Path:
        head = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + width.to_bytes(4, "big") + height.to_bytes(4, "big")
        file = self.dir / "p.png"
        file.write_bytes(head.ljust(size, b"\0")[:size])
        return file

    def test_what_fits(self) -> None:
        self.assertEqual(pictures.LARGEST, 2 * 1024 * 1024)
        self.assertEqual({k: v[1:] for k, v in pictures.PICTURES.items()}, {"logo": (400, 240), "splash": (1024, 640)})
        self.assertTrue(pictures.fits(self.png(400, 240, pictures.LARGEST), 400, 240))
        self.assertFalse(pictures.fits(self.png(400, 240, pictures.LARGEST + 1), 400, 240))
        for width, height in ((401, 1), (1, 241), (0, 1), (1, 0)):
            self.assertFalse(pictures.fits(self.png(width, height), 400, 240), (width, height))
        self.assertTrue(pictures.fits(self.png(1, 1, 24), 1, 1))
        self.assertFalse(pictures.fits(self.png(1, 1, 23), 1, 1))

    def test_one_not_copied_stays_as_it_was(self) -> None:
        self.put("config/branding/logo.png", "x")
        made = mock.Mock(share=self.share, judged=lambda _: (None, ""))
        (self.dir / "state/branding").mkdir()
        self.assertIsNone(pictures._take(made, self.dir / "state/branding", "logo", "pc"))


class Scripted(Folder):
    def test_what_the_copies_are(self) -> None:
        kept = self.dir / "state/scripts"
        kept.mkdir(mode=0o700)
        self.put("config/scripts/a.sh", "#!x\n")
        manifest = trust.Manifest(1, "required", {"config/scripts/a.sh": "h"})
        made = mock.Mock(mode=Mode.MANIFEST, manifest=manifest, share=self.share)
        made.judged = lambda name: (self.share.root / name, "")
        said: list[tuple[str, str]] = []
        fakes.patch_all(self, [(site_scripts.scripts, "kept", lambda: kept)])
        fakes.patch_all(self, [(site_scripts, "say_once", lambda *a: said.append(a))])
        for _ in range(2):
            site_scripts.sync(made)
        self.assertEqual(stat.S_IMODE(kept.stat().st_mode), 0o755)
        self.assertEqual(self.events().count("script a from the management folder"), 1)
        self.assertEqual(said[-1], ("scripts", ""))
        big = self.share.root / "config/scripts/a.sh"
        big.write_text("#" * site_scripts.scripts.LARGEST)
        self.assertEqual(site_scripts._why_not(big), "")
        made.judged = lambda name: (None, "")
        site_scripts.sync(made)
        self.assertEqual((kept / "a.sh").read_text(), "#!x\n")
        made.mode = Mode.SIG
        site_scripts.sync(made)
        self.assertIn("they need signed configuration", said[-1][1])
        self.assertFalse((kept / "a.sh").exists())


if __name__ == "__main__":
    unittest.main()
