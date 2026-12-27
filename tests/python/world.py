"""A device of version 8 that looks for an update, for the tests of the updater: a management folder and a stand-in for
GitHub, both folders of its own."""

import io
import tarfile
from pathlib import Path
from typing import Any

import fakes
import places
from otr import files, paths
from otr.updates import check, source, work
from recorder import noted

PACKAGE = "openthinrdp-9.tar.gz"


class Key:
    """A signer, as the check asks for it."""

    post_quantum = False

    def __init__(self, owner: str, there: bool = True) -> None:
        self.owner, self.there = owner, there


def package(holds: str = "install.sh") -> bytes:
    made = io.BytesIO()
    with tarfile.open(fileobj=made, mode="w:gz") as tar:
        tar.addfile(tarfile.TarInfo(holds))
    return made.getvalue()


class World(fakes.Device):
    """A device of version 8 in a folder of its own. "signed" is what stands in its signature file: good, bad or
    refused."""

    def setUp(self) -> None:
        super().setUp()
        self.share, self.hub, self.work = (self.folder / name for name in ("share", "github", "update"))
        for folder in (self.share, self.hub, self.work):
            folder.mkdir()
        self.values: dict[str, str] = {"UPDATE_GITHUB": "o/r"}
        self.running, self.managed, self.kept, self.updating, self.started = "8", False, True, None, True
        self.verified: list[tuple[str, list[str]]] = []
        self.installs: list[tuple[object, ...]] = []
        self.asked_hub: list[str] = []
        self.hub_silent = False
        self.keys = {"project": Key("the project"), "site": Key("the site", there=False)}
        self.short = ""
        self.sizes: list[int] = []
        self.retried = 0
        for owner, name, value in (
            *places.under(
                self.folder,
                paths,
                UPDATE_ASKED="asked",
                UPDATE_ANSWER="answer",
                NEWER="newer",
                LIVE_OLD="live-old",
            ),
            (work, "DIR", self.work),
            (work, "STATUS", self.work / "status"),
            (work, "NOW", self.folder / "now"),
            (work, "MISSING", self.folder / "missing"),
            (work, "GITHUB_ANSWERED", self.work / "github-checked"),
            (check.conf, "Layers", lambda real=check.conf.Layers: self.layers(real)),
            (check.device, "version", lambda: self.running),
            (check.device, "updating", lambda: self.updating),
            (check.device, "not_kept_now", lambda: not self.kept),
            (check.central, "managed", lambda: self.managed),
            (check.signed, "project", lambda: self.keys["project"]),
            (check.signed, "site", lambda: self.keys["site"]),
            (check.signed, "verify", self.verify),
            (check.packages, "retry_missing", self.retry),
            (check.shell, "apart", lambda *command, **_: noted(self.installs, command, self.started)),
            (check.disk, "lacks", lambda kb: noted(self.sizes, kb, self.short)),
            (check, "Release", self.release),
        ):
            self.patch(owner, name, value)

    def layers(self, real: type) -> Any:
        made = real(())
        made.layers = [self.values]
        return made

    def retry(self) -> None:
        self.retried += 1

    def verify(self, channel: str, file: Path, keys: list[Key]) -> None:
        self.verified.append((channel, [key.owner for key in keys]))
        said = files.value(Path(f"{file}.sig"))
        if said == "bad":
            raise check.signed.NotSigned("not signed")
        if said == "refused":
            raise check.signed.Refused("too weak")

    def release(self, repository: str, tag: str = "") -> Any:
        world = self

        class Hub(source.Folder):
            def get(self, name: str, target: Path) -> bool:
                world.asked_hub.append(f"{repository} {tag or 'latest'} {name}")
                if world.hub_silent:
                    raise source.Silent
                return super().get(name, target)

        return Hub(self.hub / (tag or "latest"))

    def publish(self, folder: Path, version: str, name: str = "LATEST.txt", **more: Any) -> None:
        """The index of VERSION (NAME) in FOLDER, its package beside it (beside versions/ for one in there)."""
        data = more.pop("data", None) or package()
        sign = more.pop("signed", "good")
        where = folder / name
        where.parent.mkdir(parents=True, exist_ok=True)
        text = f"version={version}\nfile={PACKAGE}\nsha256={check.hashlib.sha256(data).hexdigest()}\n"
        where.write_text(text + "".join(f"{key}={value}\n" for key, value in more.items()))
        Path(f"{where}.sig").write_text(sign)
        (folder / PACKAGE).write_bytes(data)

    def release_of(self, version: str, tag: str = "latest", **more: Any) -> None:
        self.publish(self.hub / tag, version, **more)

    def in_folder(self, version: str, name: str = "LATEST.txt", **more: Any) -> None:
        self.publish(self.share / "updates", version, name, **more)

    def check(self, folder: Path | None = None) -> str:
        """The status after a check."""
        check.check(folder)
        return files.value(work.STATUS)

    def shared(self) -> str:
        return self.check(self.share)

    def installed(self) -> list[object]:
        """The arguments of the installs started, after the program's."""
        return [command[3:] for command in self.installs]
