"""An install of an update, and the step through an older release: the install.sh of a package made for the test."""

import unittest
from pathlib import Path
from unittest import mock

from otr import files, paths
from otr.settings import pin
from otr.updates import install, work
from update_bridge_room import Installing


class Installs(Installing):
    def test_installed_it_says_so_and_clears_what_it_used(self) -> None:
        self.script(f"cat {self.folder}/running >{self.folder}/seen")
        (self.work / "openthinrdp-9.tar.gz").write_bytes(b"x")
        (self.work / "attempts-9").write_text("1\n")
        for file in (paths.NEWER, pin.HANDBACK):
            file.write_text("of before")
        self.assertEqual(install.install("9", back=False), 0)
        self.assertEqual((self.folder / "seen").read_text(), "2 9\n")
        self.assertEqual(files.value(self.folder / "update-version"), "9")
        self.assertRegex(self.status(), r"^up to date: 9 \(\d\d/")
        self.assertEqual(sorted(p.name for p in self.work.iterdir()), ["status"])
        self.assertFalse(paths.NEWER.exists() or pin.HANDBACK.exists() or (self.folder / "running").exists())
        self.assertIn("software update 9: installing", self.events())
        self.assertIn("software update 9 installed", self.events())
        self.assertEqual((self.added, self.handed, self.power), ([], 0, []))
        self.assertEqual(self.finished, [self.folder / "update-9.log"])

    def test_what_was_cut_off_before_is_not_run_over_what_is_installed_now(self) -> None:
        for mark in ("unfinished", "unfinished.tries"):
            (self.work / mark).write_text(f"{self.work}/pkg-10\n")
        self.assertEqual(install.install("9", back=False), 0)
        self.assertEqual(list(self.work.glob("unfinished*")), [])

    def test_a_folder_installed_by_hand_stays(self) -> None:
        by_hand = self.folder / "by-hand"
        by_hand.mkdir()
        work.MISSING.write_text("tpm\n")
        install.installed("9", by_hand)
        self.assertTrue(by_hand.is_dir())
        self.assertIn("DEGRADED: missing packages tpm", self.status())
        self.assertIn("DEGRADED", self.events())

    def test_no_package_no_install(self) -> None:
        (self.package / "install.sh").unlink()
        self.assertEqual(install.install("9", back=False), 1)
        self.assertEqual(self.status(), "ERROR 9: package not found")
        self.assertEqual(self.events(), "")

    def test_an_install_sh_that_fails_says_its_last_line(self) -> None:
        self.script("echo first; echo 'no space for grub'; echo; exit 3")
        work.Attempts("9").count = 2
        self.assertEqual(install.install("9", back=False), 1)
        self.assertEqual(
            self.status(), f"ERROR 9: install failed (code 3), attempt 2/3, log {self.folder}/update-9.log"
        )
        self.assertIn("software update 9 FAILED: install failed (code 3): no space for grub", self.events())
        self.assertFalse((self.folder / "update-version").exists())
        self.assertTrue(self.package.is_dir())

    def test_one_that_does_not_end_is_stopped(self) -> None:
        self.script("sleep 30")
        with mock.patch.object(install, "LONGEST", 1):
            self.assertEqual(install.install("9", back=False), 1)
        self.assertIn("install failed (not done in 0 minutes)", self.status())

    def test_going_back_puts_the_older_packages_first(self) -> None:
        self.assertEqual(install.install("9", back=True), 0)
        log = self.folder / "update-9.log"
        options = {"options": ("--allow-downgrades",), "log": log}
        self.assertEqual(self.added, [((Path("/d/old.deb"),), options)])
        self.assertEqual(self.handed, 0)

    def test_going_back_before_0_5_0_hands_the_pin_back(self) -> None:
        self.package.rename(self.work / "pkg-0.4.7")
        (self.work / "pkg-0.4.7/VERSION").write_text("0.4.7\n")
        self.assertEqual(install.install("0.4.7", back=True), 0)
        self.assertEqual(self.handed, 1)

    def test_going_back_stops_when_the_pin_or_the_packages_cannot_follow(self) -> None:
        for version, attribute, said in (
            ("9", "refuse", "ERROR 9: putting back its packages failed: apt says no"),
            ("0.4.7", "hand_back_fails", "ERROR 0.4.7: the PIN of the settings could not be kept: Permission denied"),
        ):
            with self.subTest(version):
                package = self.work / f"pkg-{version}"
                package.mkdir(exist_ok=True)
                (package / "VERSION").write_text(f"{version}\n")
                (package / "install.sh").write_text(f"touch {self.folder}/ran\n")
                self.refuse = False
                setattr(self, attribute, True)
                self.assertEqual(install.install(version, back=True), 1)
                self.assertIn(said, self.status())
                self.assertFalse((self.folder / "ran").exists())

    def test_the_power_asked_while_it_ran(self) -> None:
        for asked, action in (("poweroff", "poweroff"), ("anything", "reboot")):
            with self.subTest(asked):
                paths.POWER_ASKED.write_text(f"{asked}\n")
                self.package.mkdir(exist_ok=True)
                (self.package / "VERSION").write_text("9\n")
                self.script("true")
                self.power.clear()
                install.install("9", back=False)
                self.assertEqual(self.power, [("systemctl", "--no-block", action)])
                self.assertIn(f"{action} after the software update", self.events())

    def test_a_link_of_the_kiosk_in_place_of_what_was_asked_is_not_followed(self) -> None:
        elsewhere = self.folder / "elsewhere"
        elsewhere.write_text("poweroff\n")
        paths.POWER_ASKED.unlink(missing_ok=True)
        paths.POWER_ASKED.symlink_to(elsewhere)
        self.package.mkdir(exist_ok=True)
        (self.package / "VERSION").write_text("9\n")
        self.script("true")
        self.power.clear()
        install.install("9", back=False)
        self.assertEqual(self.power, [("systemctl", "--no-block", "reboot")])


if __name__ == "__main__":
    unittest.main()
