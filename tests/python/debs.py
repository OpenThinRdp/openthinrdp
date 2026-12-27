"""A small Debian mirror: real packages made here with dpkg-deb, installed by the real apt of the container the tests
run in. Never on a computer in use: the packages really go on it."""

import fcntl
import hashlib
import os
import subprocess
import tempfile
import unittest
from collections.abc import Iterable
from pathlib import Path
from unittest import mock

CONTAINER = os.geteuid() == 0 and any(map(os.path.exists, ("/.dockerenv", "/run/.containerenv")))


def dpkg(*arguments: str | Path) -> None:
    subprocess.run(["dpkg", *arguments], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@unittest.skipUnless(CONTAINER, "only in a container: it installs packages")
class Mirror(unittest.TestCase):
    """apt knows the packages of self.mirror only, and those the image of the container has. One test at a time,
    whatever file it is in: they share the packages of the container."""

    def setUp(self) -> None:
        turn = open("/run/otr-tests-packages.lock", "w", encoding="ascii")  # noqa: SIM115 - closed at cleanup
        self.addCleanup(turn.close)
        fcntl.flock(turn, fcntl.LOCK_EX)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.folder.chmod(0o755)  # apt reads the mirror as its own user
        self.mirror = self.folder / "mirror"
        self.mirror.mkdir()
        for name in ("lists/partial", "sources.list.d"):
            (self.folder / name).mkdir(parents=True)
        source = self.folder / "sources.list"
        source.write_text(f"deb [trusted=yes] file:{self.mirror} ./\n")
        settings = self.folder / "apt.conf"
        settings.write_text(
            f'Dir::Etc::sourcelist "{source}";\nDir::Etc::sourceparts "{self.folder}/sources.list.d";\n'
            f'Dir::State::lists "{self.folder}/lists";\nDir::Cache::pkgcache "";\nDir::Cache::srcpkgcache "";\n'
        )
        self.replace(mock.patch.dict(os.environ, {"APT_CONFIG": str(settings)}))
        self.made: set[str] = set()
        self.addCleanup(self.forget)

    def replace(self, patch) -> None:
        patch.start()
        self.addCleanup(patch.stop)

    def forget(self) -> None:
        if self.made:
            dpkg("--purge", "--force-all", *self.made)

    def deb(
        self,
        name: str,
        version: str = "1",
        *,
        files: Iterable[str] = (),
        settings: bool = False,
        postrm: str = "",
        **fields: str,
    ) -> Path:
        """A package of the mirror. SETTINGS: with a file in /etc that outlives its removal. FIELDS: more of its control
        file, as Depends="other". POSTRM: its script after a removal or a purge."""
        tree = self.folder / "tree" / f"{name}_{version}"
        (tree / "DEBIAN").mkdir(parents=True)
        for file in files:
            (tree / file).parent.mkdir(parents=True, exist_ok=True)
            (tree / file).write_text(f"{name} {version} {file}\n")
        if settings:
            (tree / "etc").mkdir(exist_ok=True)
            (tree / "etc" / f"{name}.conf").write_text("x\n")
            (tree / "DEBIAN/conffiles").write_text(f"/etc/{name}.conf\n")
        if postrm:
            (tree / "DEBIAN/postrm").write_text(f"#!/bin/sh\n{postrm}\n")
            (tree / "DEBIAN/postrm").chmod(0o755)
        known = {"Package": name, "Version": version, "Architecture": "all", "Installed-Size": "64"}
        known |= {"Maintainer": "t <t@example.test>", "Description": "test"}
        known |= {field.replace("_", "-"): value for field, value in fields.items()}
        control = "".join(f"{field}: {value}\n" for field, value in known.items())
        (tree / "DEBIAN/control").write_text(control)
        deb = self.mirror / f"{name}_{version}_all.deb"
        subprocess.run(["dpkg-deb", "-b", "-Zgzip", tree, deb], check=True, stdout=subprocess.DEVNULL)
        data = deb.read_bytes()
        with open(self.mirror / "Packages", "a", encoding="utf-8") as index:
            index.write(f"{control}Filename: ./{deb.name}\nSize: {len(data)}\nSHA256: ")
            index.write(f"{hashlib.sha256(data).hexdigest()}\n\n")
        self.made.add(name)
        return deb
