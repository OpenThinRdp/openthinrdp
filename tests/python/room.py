"""A device that follows a management folder, for the tests of it: its files in a folder of its own."""

import unittest
from pathlib import Path

import fakes
import places
from otr import conf, paths
from otr.settings import apply, central, folder, pin, save


def own_settings(directory: Path) -> tuple[tuple[object, str, object], ...]:
    """The settings of a device and their PIN, all in DIRECTORY."""
    layers = (directory / "conf", directory / "site", paths.HOME / "defaults.conf")
    return (
        (conf.Layers.__init__, "__defaults__", (layers,)),
        (paths, "CONF", directory / "conf"),
        (paths, "STATE", directory),
        (paths, "ETC", directory / "etc"),
        (paths, "EVENTS", directory / "events"),
        (central, "PENDING", directory / "local-pending.conf"),
        (pin, "OWN", directory / "etc/settings-pin"),
        (pin, "SITE", directory / "etc/settings-pin-site"),
        (save, "LOCK", directory / "settings.lock"),
    )


class Room(unittest.TestCase):
    """A device of its own that follows a folder."""

    def setUp(self) -> None:
        self.dir = places.folder_of(self)
        self.failed = ["apply"]
        self.runs = 0
        fakes.patch_all(
            self,
            (
                *own_settings(self.dir),
                *places.under(
                    self.dir,
                    folder,
                    STATUS="central-status",
                    MANAGED="central-managed",
                    REJECTED="central-rejected",
                    KEPT="central-release-failed",
                    NOT_APPLIED="central-not-applied",
                    WAITING="central-secrets-waiting",
                ),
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
