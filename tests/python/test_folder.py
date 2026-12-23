"""The settings of the management folder put to use when a program or a secret fails."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from otr import conf, paths
from otr.settings import apply, central, folder, pin, save


class NotApplied(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name)
        self.failed = ["apply.sh"]
        self.runs = 0
        layers = (self.dir / "conf", self.dir / "site", paths.HOME / "defaults.conf")
        for owner, name, value in (
            (conf.Layers.__init__, "__defaults__", (layers,)),
            (paths, "CONF", self.dir / "conf"),
            (paths, "STATE", self.dir),
            (paths, "ETC", self.dir / "etc"),
            (paths, "EVENTS", self.dir / "events"),
            (central, "PENDING", self.dir / "local-pending.conf"),
            (pin, "OWN", self.dir / "etc/settings-pin"),
            (pin, "SITE", self.dir / "etc/settings-pin-site"),
            (save, "LOCK", self.dir / "settings.lock"),
            (folder, "STATUS", self.dir / "central-status"),
            (folder, "MANAGED", self.dir / "central-managed"),
            (folder, "REJECTED", self.dir / "central-rejected"),
            (folder, "KEPT", self.dir / "central-release-failed"),
            (folder, "NOT_APPLIED", self.dir / "central-not-applied"),
            (apply, "everything", self.everything),
        ):
            patch = mock.patch.object(owner, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        (self.dir / "central-common.conf").write_text("NTP=ntp.example.test\n")

    def everything(self, check: object) -> list[str]:
        self.runs += 1
        return self.failed

    def apply(self) -> str:
        folder.main()
        return (self.dir / "central-status").read_text()

    def events(self) -> str:
        return (self.dir / "events").read_text()

    def test_said_once_tried_again_until_it_is_in_use(self) -> None:
        for _ in range(3):
            self.assertRegex(self.apply(), "^NOT ALL APPLIED .*apply.sh failed")
        self.assertEqual(self.runs, 3)
        self.assertEqual(self.events().count("not all of it is in use: apply.sh failed"), 1)
        self.failed = []
        self.assertRegex(self.apply(), "^in line")
        self.assertIn("all of it is in use now", self.events())
        self.apply()
        self.assertEqual(self.runs, 4)

    def test_tried_again_after_the_folder_let_the_keys_go(self) -> None:
        self.apply()
        (self.dir / "central-common.conf").unlink()
        self.assertRegex(self.apply(), "^NOT ALL APPLIED")
        self.failed = []
        self.assertRegex(self.apply(), "^no central configuration")


if __name__ == "__main__":
    unittest.main()
