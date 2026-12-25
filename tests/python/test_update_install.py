"""An install that stops in a way nobody foresaw."""

import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fakes
from otr import device, files, paths
from otr.settings import pin
from otr.updates import install, source, work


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


class Unpacking(unittest.TestCase):
    def test_a_try_cut_while_it_unpacks_leaves_the_package_of_before(self) -> None:
        """Its install.sh is what an armed resume finishes at the next start."""
        with tempfile.TemporaryDirectory() as made:
            folder = Path(made)
            (folder / "install.sh").write_text("true\n")
            with tarfile.open(folder / "package.tar.gz", "w:gz") as tar:
                tar.add(folder / "install.sh", "install.sh")
            self.assertTrue(source.unpack(folder / "package.tar.gz", folder / "pkg-9"))
            # power off in the middle: nothing after it runs
            with mock.patch.object(tarfile.TarFile, "extractall", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    source.unpack(folder / "package.tar.gz", folder / "pkg-9")
            self.assertTrue((folder / "pkg-9/install.sh").is_file())
            self.assertTrue(source.unpack(folder / "package.tar.gz", folder / "pkg-9"))
            self.assertEqual(sorted(p.name for p in folder.glob("pkg-*")), ["pkg-9"])


if __name__ == "__main__":
    unittest.main()
