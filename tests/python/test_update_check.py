"""The check for an update: the room a package asks for."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fakes import layers
from otr import conf, paths
from otr.updates import check, work
from otr.updates.source import Index


class Download(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.asked: list[int] = []
        settings = layers()
        for owner, name, value in (
            (paths, "STATE", self.folder),
            (work, "DIR", self.folder),
            (conf, "Layers", lambda: settings),
            (check.disk, "lacks", lambda kb: self.asked.append(kb) or ""),
        ):
            patch = mock.patch.object(owner, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def download(self, management: Path | None) -> None:
        updater = check.Updater(management, pressed=False)
        index = Index("9", "openthinrdp-9.tar.gz", "0" * 64, "", "")
        with self.assertRaisesRegex(check.Ends, "download of openthinrdp-9.tar.gz failed"):
            updater._download(mock.Mock(get=lambda *_: False), index)

    def test_what_is_left_of_a_package_says_nothing_of_its_size(self) -> None:
        (self.folder / "openthinrdp-9.tar.gz").write_bytes(b"cut")
        self.download(None)
        self.assertEqual(self.asked, [work.GUESS * 3])

    def test_the_size_published_in_the_folder(self) -> None:
        (self.folder / "updates").mkdir()
        (self.folder / "updates/openthinrdp-9.tar.gz").write_bytes(bytes(5 << 10))
        self.download(self.folder)
        self.assertEqual(self.asked, [15])


if __name__ == "__main__":
    unittest.main()
