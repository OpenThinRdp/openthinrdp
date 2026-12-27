"""An install of an update, and the step through an older release: the install.sh of a package made for the test."""

import io
import os
import tarfile
import unittest
from pathlib import Path
from unittest import mock

import fakes
from otr import apt, files, paths
from otr.settings import pin
from otr.updates import bridge, install, source, work
from world import World

RESUME = """resume_arm(){ echo "arm $*" >>$FAKE/resume; [ ! -e $FAKE/arm-fails ]; }
resume_disarm(){ echo disarm >>$FAKE/resume; }
"""


class Installing(fakes.Device):
    """The package of version 9, unpacked by the updater, ready for its install.sh."""

    def setUp(self) -> None:
        super().setUp()
        self.work = self.folder / "update"
        self.package = self.work / "pkg-9"
        self.package.mkdir(parents=True)
        (self.package / "VERSION").write_text("9\n")
        self.script("true")
        self.added: list[tuple[tuple[object, ...], dict[str, object]]] = []
        self.finished: list[Path] = []
        self.refuse = self.hand_back_fails = False
        self.handed = 0
        self.power: list[tuple[object, ...]] = []
        for owner, name, value in (
            (paths, "LOG", self.folder),
            (paths, "NEWER", self.folder / "newer"),
            (paths, "POWER_ASKED", self.folder / "power"),
            (paths, "KIOSK_RUN", self.folder),
            (install.device, "UPDATE", self.folder / "running"),
            (install.device, "UPDATE_LOCK", self.folder / "lock"),
            (work, "DIR", self.work),
            (work, "STATUS", self.work / "status"),
            (work, "MISSING", self.folder / "missing"),
            (pin, "HANDBACK", self.folder / "handback"),
            (pin, "hand_back", self.hand_back),
            (install.packages, "debs", lambda _, back: [Path("/d/old.deb")] if back else []),
            (apt, "finish", lambda log: self.finished.append(log)),
            (apt, "add", self.add),
            (install.shell, "done", lambda *command: self.power.append(command)),
        ):
            self.patch(owner, name, value)

    def script(self, text: str) -> None:
        (self.package / "install.sh").write_text(text + "\n")

    def add(self, *debs: object, **more: object) -> None:
        if self.refuse:
            raise apt.Refused("apt says no")
        self.added.append((debs, more))

    def hand_back(self) -> None:
        if self.hand_back_fails:
            raise OSError(13, "Permission denied")
        self.handed += 1

    def status(self) -> str:
        return files.value(work.STATUS)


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


def release(script: str) -> bytes:
    made = io.BytesIO()
    with tarfile.open(fileobj=made, mode="w:gz") as tar:
        info = tarfile.TarInfo("install.sh")
        info.size = len(script)
        tar.addfile(info, io.BytesIO(script.encode()))
    return made.getvalue()


class Step(World):
    """The device goes through version 7 first: its release, its own install.sh."""

    def setUp(self) -> None:
        super().setUp()
        self.programs = self.folder / "programs"
        (self.programs / "lib").mkdir(parents=True)
        (self.programs / "lib/resume.sh").write_text(RESUME.replace("$FAKE", str(self.folder)))
        self.script(f"echo $OTR_BRIDGE_DEPTH $HOME >{self.folder}/ran")
        for owner, name, value in (
            (bridge, "PROGRAMS", self.programs),
            (bridge, "ROOTFS", self.folder / "rootfs"),
            (bridge, "DIR", self.work / "bridge"),
            (bridge, "Release", self.release),
            (bridge.signed, "project", self.project),
        ):
            self.patch(owner, name, value)

    def project(self, programs: Path | None = None) -> object:
        return bridge.signed.Key(
            "the package" if programs else "the project",
            Path("/nothing"),
            Path("/package.pem" if programs else "/ours.pem"),
        )

    def script(self, text: str, **more: str) -> None:
        data = release(text + "\n")
        self.release_of("7", "v7", data=data, **more)

    def step(self) -> int:
        return bridge.main("7")

    def failed(self, said: str, *, kept: bool = False) -> None:
        with mock.patch("sys.stdout", new_callable=io.StringIO) as printed:
            self.assertEqual(self.step(), 1)
        self.assertIn(said, printed.getvalue())
        self.assertEqual(bridge.DIR.exists(), kept)
        self.assertFalse((self.folder / "update-version").exists())

    def resumed(self) -> list[str]:
        return (files.read(self.folder / "resume") or "").splitlines()

    def test_made_it_leaves_nothing_behind_but_the_version(self) -> None:
        work.GITHUB_ANSWERED.write_text("latest stable\n")
        self.assertEqual(self.step(), 0)
        self.assertEqual((self.folder / "ran").read_text().split(), ["1", str(self.folder)])
        self.assertEqual(files.value(self.folder / "update-version"), "7")
        self.assertFalse(bridge.DIR.exists() or work.GITHUB_ANSWERED.exists())
        self.assertEqual(self.resumed(), [f"arm {self.work}/bridge/pkg {self.folder}/rootfs", "disarm"])
        self.assertIn("software update 7 (the step before a newer release) installed", self.events())
        self.assertEqual(self.asked_hub[0], "o/r v7 LATEST.txt")
        self.assertEqual(self.verified, [("github", ["the project", "the package"])])

    def test_the_post_quantum_key_of_the_package_only_when_the_device_has_none(self) -> None:
        with mock.patch.object(bridge.signed, "mldsa_key", lambda data: b""):
            self.assertEqual(bridge._keys()[0].mldsa, Path("/package.pem"))
        with mock.patch.object(bridge.signed, "mldsa_key", lambda data: b"key"):
            self.assertEqual(bridge._keys()[0].mldsa, Path("/ours.pem"))

    def test_without_a_setting_the_releases_of_the_project(self) -> None:
        del self.values["UPDATE_GITHUB"]
        self.release = lambda repository, tag: self.asked_hub.append(repository) or source.Folder(self.hub / tag)
        with mock.patch.object(bridge, "Release", self.release):
            self.step()
        self.assertEqual(self.asked_hub, ["OpenThinRdp/openthinrdp"])

    def test_what_does_not_come_leaves_the_device_as_it_was(self) -> None:
        index = self.hub / "v7/LATEST.txt"
        package = self.hub / "v7/openthinrdp-9.tar.gz"
        good = index.read_text()
        for case, change, said in (
            ("no release", index.unlink, "no release 7 on GitHub"),
            ("another version", lambda: index.write_text(good.replace("=7", "=8")), "LATEST.txt of 7 is not valid"),
            ("no index", lambda: index.write_text("x\n"), "LATEST.txt of 7 is not valid"),
            ("signature", lambda: Path(f"{index}.sig").write_text("bad"), "LATEST.txt of 7: not signed"),
            ("cut package", lambda: package.write_bytes(b"cut"), "openthinrdp-9.tar.gz did not come whole"),
            ("no package", package.unlink, "openthinrdp-9.tar.gz did not come whole"),
            ("no room", lambda: setattr(self, "short", "disk full"), "disk full"),
            ("silent", lambda: setattr(self, "hub_silent", True), "GitHub does not answer"),
        ):
            with self.subTest(case):
                self.short, self.hub_silent = "", False
                self.script("true")
                change()
                self.failed(said)
        self.assertEqual(self.resumed(), [])
        self.assertIn("software update 7 (the step before a newer release) FAILED: disk full", self.events())

    def test_the_room_asked_is_that_of_a_package_not_known_yet(self) -> None:
        self.step()
        self.assertEqual(self.sizes, [work.GUESS * 3])

    def test_a_package_that_cannot_be_unpacked_or_prepared(self) -> None:
        self.release_of("7", "v7", data=b"no archive")
        self.failed("openthinrdp-9.tar.gz cannot be unpacked")
        self.script("true")
        (self.folder / "arm-fails").touch()
        self.failed("the install cannot be prepared (disk full?)")
        self.assertFalse((self.folder / "ran").exists())

    def test_an_install_that_did_not_end_keeps_its_package(self) -> None:
        self.script("exit 4")
        self.failed("its install.sh failed (code 4)", kept=True)
        self.assertEqual(len(self.resumed()), 1)  # armed still: the next start runs it
        self.script("sleep 30")
        with mock.patch.multiple(bridge, WHOLE=2, LEAST=0):
            self.failed("timed out", kept=True)

    def test_a_try_that_fails_early_keeps_the_package_of_the_one_still_armed(self) -> None:
        self.script("exit 4")
        self.failed("its install.sh failed (code 4)", kept=True)
        (self.work / "unfinished").write_text(f"{bridge.DIR}/pkg\n")  # as lib/resume.sh armed it
        self.hub_silent = True
        self.failed("GitHub does not answer", kept=True)
        self.assertTrue((bridge.DIR / "pkg/install.sh").is_file())

    def test_without_time_left_to_install_the_package_waits_for_the_next_try(self) -> None:
        with mock.patch.object(bridge, "LEAST", bridge.WHOLE + 1):
            self.failed("the download took too long", kept=True)
        self.assertFalse((self.folder / "ran").exists())
        self.assertEqual(self.resumed(), [])
        (self.hub / "v7/openthinrdp-9.tar.gz").unlink()  # not downloaded again
        self.assertEqual(self.step(), 0)

    def test_one_step_only(self) -> None:
        with mock.patch.dict(os.environ, OTR_BRIDGE_DEPTH="1"), mock.patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(self.step(), 1)
        self.assertEqual(self.asked_hub, [])


if __name__ == "__main__":
    unittest.main()
