"""What the tests of test_scripts*.py share."""

import hashlib
import unittest
from pathlib import Path

import places
from fakes import patch_all
from otr import conf, events, paths, shell
from otr.report.share import Share as RealShare
from otr.report.trust import Manifest, Mode
from otr.report.trust import Trust as Judge

# the same cases as the manager reads them by
HEADS = Path(__file__).resolve().parents[1] / "fixtures/script-heads.json"


class Room(unittest.TestCase):
    """A device of its own in a temporary folder: state, /etc, /run, the events and the units asked of systemd."""

    def setUp(self) -> None:
        self.room = places.folder_of(self)
        self.room.chmod(0o755)  # the kiosk account reads the scripts in it
        for name in ("state", "etc", "run"):
            (self.room / name).mkdir(mode=0o755)
        self.said: list[str] = []
        self.units: list[tuple[str, tuple[str, ...], list[str]]] = []
        self.free = True  # systemd takes a unit of this name
        self.settings: dict[str, str] = {}
        real = conf.Layers

        def read(*_: object) -> conf.Layers:
            made = real(())
            made.layers = [self.settings]
            return made

        patch_all(
            self,
            (
                *places.under(self.room, paths, STATE="state", ETC="etc", RUN="run", SCRIPT_SESSION_MARK="run/session"),
                (events, "event", self.said.append),
                (shell, "apart", self.apart),
                (conf, "Layers", read),
            ),
        )

    def apart(self, unit: str, *command: object, options: tuple[str, ...] = ()) -> bool:
        if self.free:
            self.units.append((unit, tuple(options), [str(word) for word in command[1:]]))
        return self.free

    def script(self, name: str, text: str, folder: str = "state") -> Path:
        where = self.room / folder / "scripts"
        where.mkdir(mode=0o755, exist_ok=True)
        path = where / f"{name}.sh"
        path.write_text(text, encoding="utf-8")
        path.chmod(0o644)
        return path

    def heard(self) -> str:
        return "\n".join(self.said)


class Share:
    names = RealShare.names

    def __init__(self, root: Path) -> None:
        self.root = root

    def take(self, name: str) -> Path | None:
        copy = self.root.parent / name.replace("/", "_")
        try:
            copy.write_bytes((self.root / name).read_bytes())
        except OSError:
            return None
        return copy

    def has(self, name: str) -> bool:
        return (self.root / name).is_file()


class Trust:
    """What report.trust.Trust says of a file, from a manifest written here."""

    judged = Judge.judged

    def __init__(self, share: Share, mode: Mode, listed: dict[str, str]) -> None:
        self.share, self.mode, self.manifest = share, mode, Manifest(1, "required", listed)

    def refusal(self, name: str, copy: Path) -> str:
        sha = hashlib.sha256(copy.read_bytes()).hexdigest()
        return "" if self.manifest.files.get(name) == sha else "is not the file the signed manifest lists"
