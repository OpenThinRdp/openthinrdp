"""The check for an update: the room a package asks for, how often and where it is installed."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import fakes
from fakes import layers
from otr import apt, conf, paths
from otr.updates import check, work
from otr.updates.source import Index
from recorder import noted


class Checking(unittest.TestCase):
    """A check in a folder of its own, for the version "9"."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.asked: list[int] = []
        self.index = Index("9", "openthinrdp-9.tar.gz", "0" * 64, "", "")
        settings = layers()
        fakes.patch_all(
            self,
            (
                (paths, "STATE", self.folder),
                (work, "DIR", self.folder),
                (work, "GITHUB_ANSWERED", self.folder / "github-checked"),
                (conf, "Layers", lambda: settings),
                (check.disk, "lacks", lambda kb: noted(self.asked, kb, "")),
            ),
        )


class Download(Checking):
    def download(self, management: Path | None) -> None:
        updater = check.Updater(management, pressed=False)
        with self.assertRaisesRegex(check.Ends, "download of openthinrdp-9.tar.gz failed"):
            updater._download(mock.Mock(get=lambda *_: False), self.index)

    def test_what_is_left_of_a_package_says_nothing_of_its_size(self) -> None:
        (self.folder / "openthinrdp-9.tar.gz").write_bytes(b"cut")
        self.download(None)
        self.assertEqual(self.asked, [work.GUESS * 3])

    def test_the_size_published_in_the_folder(self) -> None:
        (self.folder / "updates").mkdir()
        (self.folder / "updates/openthinrdp-9.tar.gz").write_bytes(bytes(5 << 10))
        self.download(self.folder)
        self.assertEqual(self.asked, [15])


class Install(Checking):
    def setUp(self) -> None:
        super().setUp()
        self.attempts = work.Attempts("9")
        fakes.patch_all(
            self,
            (
                (check.device, "version", lambda: "8"),
                (check.device, "not_kept_now", lambda: False),
                (check, "unpack", lambda *_: True),
                (work, "NOW", self.folder / "now"),
                (work, "say", lambda _: None),
            ),
        )

    def tried(self, count: int, ago: float) -> str:
        """What the check says after COUNT installs, the last one AGO seconds before; "" = nothing."""
        self.attempts.count = count
        os.utime(self.attempts.file, (time.time() - ago,) * 2)
        try:
            check.Updater(None, pressed=False)._wanted(self.index)
        except check.Ends as why:
            return str(why)
        return "installs"

    def test_a_failed_install_from_github_is_tried_again_ten_minutes_later(self) -> None:
        installs: list[tuple[object, ...]] = []

        def get_signed(_: object, name: str, target: Path, __: object) -> bool:
            target.write_text(f"version=9\nfile=openthinrdp-9.tar.gz\nsha256={'0' * 64}\n")
            return True

        fakes.patch_all(
            self,
            (
                (check, "get_signed", get_signed),
                (check.signed, "verify", lambda *_: None),
                (check.Updater, "_keys", lambda _: []),
                (check.Updater, "_download", lambda *_: self.folder / "package"),
                (check.central, "managed", lambda: False),
                (check.device, "updating", lambda: None),
                (apt, "finish", lambda: True),
                (check.shell, "apart", lambda *command, **_: noted(installs, command, True)),
                (check.events, "event", lambda _: None),
                (paths, "UPDATE_ASKED", self.folder / "asked"),
            ),
        )
        check.check()  # started; the install then fails, and writes nothing here
        check.check()  # five minutes later: too soon
        os.utime(self.attempts.file, (time.time() - 660,) * 2)
        check.check()
        self.assertEqual(len(installs), 2)

    def test_three_installs_at_most_ten_minutes_apart(self) -> None:
        # on a new device apt is busy for minutes: tries one after the other would all be spent
        self.assertEqual(self.tried(1, ago=590), "")
        self.assertEqual(self.tried(1, ago=610), "installs")
        self.assertIn("3 failed attempts", self.tried(3, ago=3600))

    def test_in_a_unit_of_its_own_and_counted_only_when_it_started(self) -> None:
        # a child of the service that checks would be killed with it, half way through the install
        systemd_run = self.folder / "systemd-run"
        systemd_run.write_text(f'#!/bin/sh\necho "$@" >>{self.folder}/asked\n[ ! -e {self.folder}/fail ]\n')
        systemd_run.chmod(0o755)
        updater = check.Updater(None, pressed=False)
        with mock.patch.dict(os.environ, PATH=f"{self.folder}:{os.environ['PATH']}"):
            updater._start(self.index, self.folder / "package", False)
            self.assertEqual(self.attempts.count, 1)
            (self.folder / "fail").touch()
            with self.assertRaisesRegex(check.Ends, "could not be started"):
                updater._start(self.index, self.folder / "package", False)
            (self.folder / "fail").unlink()
            before = (self.folder / "asked").read_text()
            with mock.patch.object(check.shell, "active", lambda _: True), self.assertRaises(check.Ends):
                updater._start(self.index, self.folder / "package", False)  # one is installing: not a second one
            self.assertEqual((self.folder / "asked").read_text(), before)
        self.assertEqual(self.attempts.count, 1)
        asked = (self.folder / "asked").read_text().splitlines()[0].split()
        self.assertIn("--unit=openthinrdp-update", asked)
        self.assertEqual(asked[-4:], [str(paths.HOME / "run"), "updates.main", "install", "9"])


if __name__ == "__main__":
    unittest.main()
