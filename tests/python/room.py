"""A device that follows a management folder, for the tests of it: its files in a folder of its own."""

import tempfile
import unittest
from pathlib import Path

import fakes
from otr import conf, paths
from otr.settings import apply, central, folder, pin, save


class Room(unittest.TestCase):
    """A device of its own that follows a folder."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name)
        self.failed = ["apply"]
        self.runs = 0
        layers = (self.dir / "conf", self.dir / "site", paths.HOME / "defaults.conf")
        fakes.patch_all(
            self,
            (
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
                (apply, "put_to_use", self.put_to_use),
            ),
        )
        (self.dir / "central-common.conf").write_text("NTP=ntp.example.test\n")

    def put_to_use(self, check: object) -> list[str]:
        self.runs += 1
        return self.failed

    def apply(self) -> str:
        folder.main()
        return (self.dir / "central-status").read_text()

    def events(self) -> str:
        return (self.dir / "events").read_text()

    def common(self, text: str) -> str:
        (self.dir / "central-common.conf").write_text(text)
        return self.apply()

    def managed(self) -> list[str]:
        return (self.dir / "central-managed").read_text().split()
