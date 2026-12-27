"""What the tests of test_unread*.py share."""

import errno
import unittest
from collections.abc import Callable
from pathlib import Path

import fakes
import places
from otr import paths
from otr.settings import folder


class Unread(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = places.folder_of(self)
        fakes.patch_all(self, [(paths, "STATE", self.dir), (paths, "EVENTS", self.dir / "events")])

    def file(self, name: str, text: str) -> Path:
        made = self.dir / name
        made.write_text(text)
        return made

    def unreadable(self, *lost: Path) -> None:
        """These are there, and reading them fails."""
        read = Path.read_bytes

        def reading(path: Path) -> bytes:
            if path in lost:
                raise OSError(errno.EIO, "I/O error", str(path))
            return read(path)

        fakes.patch_all(self, [(Path, "read_bytes", reading)])

    def kept(self, file: Path, text: str, step: Callable[[], object]) -> None:
        """STEP may fail, and FILE still holds TEXT."""
        self.unreadable(file)
        try:
            step()
        except OSError:
            pass
        with file.open() as f:
            self.assertEqual(f.read(), text)

    def says_unread(self, made: folder.FolderRun) -> None:
        self.assertIn("cannot be read", made._followed())
