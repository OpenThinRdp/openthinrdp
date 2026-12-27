"""What the tests of test_files*.py share."""

import os
import stat
import unittest
from pathlib import Path

import places


class Room(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = places.folder_of(self)
        self.addCleanup(os.umask, os.umask(0o022))

    @staticmethod
    def mode(path: Path) -> int:
        return stat.S_IMODE(path.stat().st_mode)
