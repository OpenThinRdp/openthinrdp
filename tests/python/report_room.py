"""What the tests of test_report*.py share."""

import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import places
from otr import conf, elsewhere, files, paths
from otr.report.share import Share
from otr.report.trust import Trust

SHA = "a" * 64


KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIKey{} {}"


NOW = time.mktime((2026, 1, 1, 12, 0, 0, 0, 0, -1))


class Folder(unittest.TestCase):
    """A device and a management folder that is a directory; a file signed with the key of the site has a .sig next to
    it."""

    def setUp(self) -> None:
        self.dir = places.folder_of(self)
        for name in ("state", "etc", "log", "share/config"):
            (self.dir / name).mkdir(parents=True)
        patched = (
            mock.patch.object(paths, "STATE", self.dir / "state"),
            mock.patch.object(elsewhere, "LISTED", self.dir / "elsewhere"),
            mock.patch.object(paths, "ETC", self.dir / "etc"),
            mock.patch.object(paths, "LOG", self.dir / "log"),
            mock.patch.object(paths, "EVENTS", self.dir / "ev"),
            mock.patch.object(Trust, "signed_by_site", lambda _self, copy: Path(f"{copy}.sig").exists()),
        )
        for p in patched:
            p.start()
            self.addCleanup(p.stop)
        self.share = Share("//fs/folder", "", self.dir / "report.log")
        self.share.root, self.share.private = self.dir / "share", tempfile.TemporaryDirectory()
        self.addCleanup(self.share.private.cleanup)

    def put(self, name: str, text: str, *, signed: bool = False) -> None:
        file = self.share.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode("utf-8", "surrogateescape"))
        Path(f"{file}.sig").unlink(missing_ok=True)
        if signed:
            Path(f"{file}.sig").write_text("signed")

    def trust(self, *, required: bool = False) -> Trust:
        layer = self.dir / "conf"
        layer.write_text("CONFIG_SIGNED=required\n" if required else "")
        return Trust(self.share, conf.Layers((layer,)))

    def state(self, name: str) -> str | None:
        file = paths.STATE / name
        return files.read(file)

    def events(self) -> str:
        return paths.EVENTS.read_text() if paths.EVENTS.exists() else ""


def png(width: int, height: int, fill: str = "") -> str:
    """The head of a PNG of that size (what is checked of it), FILL after it."""
    head = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + width.to_bytes(4, "big") + height.to_bytes(4, "big")
    return head.decode("utf-8", "surrogateescape") + fill


def report(name: str, **values: str) -> dict[str, str]:
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(NOW))
    return {"HOSTNAME": name, "IP": "10.0.0.2/24", "UPDATED": stamp, **values}
