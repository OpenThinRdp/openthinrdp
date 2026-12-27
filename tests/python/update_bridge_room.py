"""What the tests of test_update_bridge*.py share."""

import io
import tarfile
from pathlib import Path

import fakes
from otr import apt, files, paths
from otr.settings import pin
from otr.updates import install, work

RESUME = """resume_arm(){ echo "arm $*" >>$FAKE/resume; [ ! -e $FAKE/arm-fails ]; }
resume_disarm(){ echo disarm >>$FAKE/resume; }
"""


class Installing(fakes.Device):
    """The package of version 9, unpacked by the updater, ready for its install.sh."""

    def setUp(self) -> None:
        super().setUp()
        self.work = self.folder / "update"
        self.package = self.work / "pkg-9"
        self.package.mkdir(parents=True)
        (self.package / "VERSION").write_text("9\n")
        self.script("true")
        self.added: list[tuple[tuple[object, ...], dict[str, object]]] = []
        self.finished: list[Path] = []
        self.refuse = self.hand_back_fails = False
        self.handed = 0
        self.power: list[tuple[object, ...]] = []
        for owner, name, value in (
            (paths, "LOG", self.folder),
            (paths, "NEWER", self.folder / "newer"),
            (paths, "POWER_ASKED", self.folder / "power"),
            (paths, "KIOSK_RUN", self.folder),
            (install.device, "UPDATE", self.folder / "running"),
            (install.device, "UPDATE_LOCK", self.folder / "lock"),
            (work, "DIR", self.work),
            (work, "STATUS", self.work / "status"),
            (work, "MISSING", self.folder / "missing"),
            (pin, "HANDBACK", self.folder / "handback"),
            (pin, "hand_back", self.hand_back),
            (install.packages, "debs", lambda _, back: [Path("/d/old.deb")] if back else []),
            (apt, "finish", lambda log: self.finished.append(log)),
            (apt, "add", self.add),
            (install.shell, "done", lambda *command: self.power.append(command)),
        ):
            self.patch(owner, name, value)

    def script(self, text: str) -> None:
        (self.package / "install.sh").write_text(text + "\n")

    def add(self, *debs: object, **more: object) -> None:
        if self.refuse:
            raise apt.Refused("apt says no")
        self.added.append((debs, more))

    def hand_back(self) -> None:
        if self.hand_back_fails:
            raise OSError(13, "Permission denied")
        self.handed += 1

    def status(self) -> str:
        return files.value(work.STATUS)


def release(script: str) -> bytes:
    made = io.BytesIO()
    with tarfile.open(fileobj=made, mode="w:gz") as tar:
        info = tarfile.TarInfo("install.sh")
        info.size = len(script)
        tar.addfile(info, io.BytesIO(script.encode()))
    return made.getvalue()
