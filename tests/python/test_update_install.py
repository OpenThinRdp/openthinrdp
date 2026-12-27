"""An install that stops in a way nobody foresaw."""

import re
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fakes
from otr import device, files, paths
from otr.settings import pin
from otr.updates import install, source, work
from otr.updates.check import outside
from otr.updates.source import Index, unpack


class TheTimeOfAnInstall(unittest.TestCase):
    def test_the_end_at_the_next_start_is_given_the_same_time(self) -> None:
        """A slow device that finishes in the background finishes at the start too."""
        image = Path(__file__).parents[2] / "rootfs"
        resume = (image / "opt/openthinrdp/update-resume.sh").read_text(encoding="utf-8")
        unit = (image / "etc/systemd/system/openthinrdp-update-resume.service").read_text(encoding="utf-8")
        self.assertEqual(install.LONGEST, 3600)
        self.assertIn(f"timeout {install.LONGEST} bash ./install.sh", resume)
        # the unit waits longer than the script, which says in the events how it ended
        self.assertGreater(int(re.search(r"^TimeoutStartSec=(\d+)min$", unit, re.MULTILINE)[1]) * 60, install.LONGEST)


class AnError(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = self.folder = Path(temporary.name)
        (folder / "pkg-9").mkdir()
        (folder / "pkg-9/install.sh").touch()
        (folder / "power").write_text("poweroff\n")
        self.called: list[tuple[str, ...]] = []
        fakes.patch_all(
            self,
            (
                (paths, "EVENTS", folder / "events"),
                (paths, "LOG", folder),
                (device, "UPDATE", folder / "running"),
                (device, "UPDATE_LOCK", folder / "lock"),
                (work, "DIR", folder),
                (work, "STATUS", folder / "status"),
                (pin, "HANDBACK", folder / "handback"),
                (paths, "POWER_ASKED", folder / "power"),
                (paths, "KIOSK_RUN", folder),
                (install, "_run", mock.Mock(side_effect=OSError(28, "No space left on device"))),
                (install.shell, "succeeds", lambda *command: self.called.append(command)),
            ),
        )

    def test_the_state_says_failed_and_the_power_off_asked_is_done(self) -> None:
        self.assertEqual(install.install("9", back=False), 1)
        self.assertIn("ERROR 9: OSError(28, 'No space left on device')", (self.folder / "status").read_text())
        self.assertFalse((self.folder / "running").exists())
        self.assertIn(("systemctl", "--no-block", "poweroff"), self.called)

    def test_an_update_beside_another_one_leaves_its_progress_as_it_is(self) -> None:
        running = self.folder / "running"
        running.write_text("40 8\n")
        with mock.patch.object(install, "LONGEST", 0), files.locked(device.UPDATE_LOCK, 0):
            self.assertEqual(install.install("9", back=False), 1)
        self.assertEqual(running.read_text(), "40 8\n")

    def test_a_state_that_cannot_be_written_is_a_failed_install_too(self) -> None:
        with mock.patch.object(work, "say", side_effect=[None, OSError(28, "No space left on device")]):
            self.assertEqual(install.install("9", back=False), 1)
        self.assertIn("software update 9 FAILED", (self.folder / "events").read_text())


class OfAnotherVersion(unittest.TestCase):
    def test_a_package_that_says_another_version_is_not_installed(self) -> None:
        with tempfile.TemporaryDirectory() as made:
            folder = Path(made)
            (folder / "pkg-9").mkdir()
            (folder / "pkg-9/VERSION").write_text("8\n")
            (folder / "pkg-9/install.sh").write_text(f"touch {folder}/ran\n")
            patches = (
                (paths, "EVENTS", folder / "events"),
                (paths, "LOG", folder),
                (paths, "STATE", folder),
                (paths, "NEWER", folder / "newer"),
                (paths, "POWER_ASKED", folder / "power"),
                (paths, "KIOSK_RUN", folder),
                (device, "UPDATE", folder / "running"),
                (device, "UPDATE_LOCK", folder / "lock"),
                (work, "DIR", folder),
                (work, "STATUS", folder / "status"),
                (pin, "HANDBACK", folder / "handback"),
            )
            fakes.patch_all(self, patches)
            self.assertEqual(install.install("9", back=False), 1)
            self.assertIn("ERROR 9: the package is of version 8", (folder / "status").read_text())
            self.assertFalse((folder / "ran").exists())
            self.assertFalse((folder / "update-version").exists())


def _member(name: str, link: str = "") -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    if link:
        info.type, info.linkname = tarfile.SYMTYPE, link
    return info


def _pack(package: Path, members: list[tarfile.TarInfo]) -> None:
    with tarfile.open(package, "w:gz") as tar:
        for each in members:
            tar.addfile(each)


class Unpacking(unittest.TestCase):
    def test_nothing_of_a_package_lands_outside_its_folder(self) -> None:
        with tempfile.TemporaryDirectory() as made:
            folder = Path(made)
            package, out = folder / "package.tar.gz", folder / "out"
            out.mkdir()
            for case, members, taken in (
                ("a name that climbs out", [_member("../out/a")], False),
                ("through a link that leads out", [_member("l", str(out)), _member("l/b")], False),
                ("through a relative link that leads out", [_member("l", "../out"), _member("l/c")], False),
                ("a name from the root of the disk, taken as one inside", [_member(f"{out}/d")], True),
            ):
                with self.subTest(case):
                    _pack(package, members)
                    self.assertEqual(source.unpack(package, folder / "pkg-9"), taken)
                    self.assertEqual(list(out.iterdir()), [])

    def test_a_try_cut_while_it_unpacks_leaves_the_package_of_before(self) -> None:
        """Its install.sh is what an armed resume finishes at the next start."""
        with tempfile.TemporaryDirectory() as made:
            folder = Path(made)
            (folder / "install.sh").write_text("true\n")
            with tarfile.open(folder / "package.tar.gz", "w:gz") as tar:
                tar.add(folder / "install.sh", "install.sh")
            self.assertTrue(source.unpack(folder / "package.tar.gz", folder / "pkg-9"))
            # power off in the middle: nothing after it runs
            with (
                mock.patch.object(tarfile.TarFile, "extractall", side_effect=KeyboardInterrupt),
                self.assertRaises(KeyboardInterrupt),
            ):
                source.unpack(folder / "package.tar.gz", folder / "pkg-9")
            self.assertTrue((folder / "pkg-9/install.sh").is_file())
            self.assertTrue(source.unpack(folder / "package.tar.gz", folder / "pkg-9"))
            self.assertEqual(sorted(p.name for p in folder.glob("pkg-*")), ["pkg-9"])


class Reading(unittest.TestCase):
    """The hours of the updates, the index of a release, its package."""

    def test_hours(self) -> None:
        for hours, inside in (
            ("02-05", {2, 3, 4}),
            ("22-6", {22, 23, 0, 1, 2, 3, 4, 5}),
            ("3-3", set(range(24))),
            ("", set(range(24))),
        ):
            self.assertEqual({hour for hour in range(24) if not outside(hours, hour)}, inside, hours)

    def test_index(self) -> None:
        good = f"version=1.2.3\nfile=openthinrdp-update-1.2.3.tar.gz\nsha256={'0f' * 32}\n"
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "LATEST.txt"
            self.assertIsNone(Index.read(file))
            for text, version in (
                (good, "1.2.3"),
                (good.replace("\n", "\r\n"), "1.2.3"),
                (good.replace("=1.2.3", "=1 2"), None),
                (good.replace("=open", "=../open"), None),
                (good.replace("tar.gz", "zip"), None),
                (good[:-2], None),
            ):
                file.write_text(text, newline="")
                index = Index.read(file)
                self.assertEqual(index and index.version, version, text)

    def test_a_package_is_whole_or_not_there(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            here = Path(folder)
            (here / "in").mkdir()
            (here / "in/install.sh").write_text("exit 0\n" * 2000)
            subprocess.run(["tar", "-czf", here / "good.tar.gz", "-C", here / "in", "."], check=True)
            (here / "cut.tar.gz").write_bytes((here / "good.tar.gz").read_bytes()[:60])
            self.assertFalse(unpack(here / "cut.tar.gz", here / "pkg"))
            self.assertEqual(sorted(p.name for p in here.iterdir()), ["cut.tar.gz", "good.tar.gz", "in"])
            self.assertTrue(unpack(here / "good.tar.gz", here / "pkg"))
            self.assertTrue((here / "pkg/install.sh").is_file())
            self.assertFalse(unpack(here / "cut.tar.gz", here / "pkg"))
            self.assertEqual(sorted(p.name for p in here.iterdir()), ["cut.tar.gz", "good.tar.gz", "in", "pkg"])
            self.assertEqual((here / "pkg/install.sh").read_text(), "exit 0\n" * 2000)  # the one of before


if __name__ == "__main__":
    unittest.main()
