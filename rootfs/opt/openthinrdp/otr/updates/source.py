"""Where the updates come from: a folder or a release on GitHub, and the signed index in it."""

import hashlib
import http.client
import os
import re
import shutil
import tarfile
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from .. import conf, files, signed
from .work import VERSION

INDEX = "LATEST.txt"
SERVER = "https://github.com"
LONGEST = 1800  # seconds for one file: a server that sends a trickle is cut
# bytes of a file of the management folder: a package, or one that is read whole (an index, a signature, the notice)
PACKAGE, SMALL = 2 << 30, 1 << 20


def _copy(answer: IO[bytes], file: IO[bytes], end: float) -> None:
    """In pieces: a download slower than LONGEST is given up."""
    while block := answer.read(1 << 16):
        file.write(block)
        if time.monotonic() > end:
            raise TimeoutError


class Silent(Exception):
    """No answer, or one that does not say whether the file is there: asked again at the next run."""


class Folder:
    def __init__(self, root: Path) -> None:
        self.root = root

    def get(self, name: str, target: Path) -> bool:
        """The file NAME of this source as TARGET; False = it is not there."""
        try:
            files.copy(self.root / name, target, PACKAGE if name.endswith(".tar.gz") else SMALL)
        except FileNotFoundError:
            return False
        except OSError as e:
            raise Silent from e
        return True


class Web:
    """The files at an https address."""

    def __init__(self, url: str) -> None:
        self.url = url

    def get(self, name: str, target: Path) -> bool:
        end = time.monotonic() + LONGEST
        try:
            # an https address of the project or of a release on GitHub, what arrives is checked by signature and hash
            # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
            with urllib.request.urlopen(f"{self.url}/{name}", timeout=60) as answer, target.open("wb") as file:
                _copy(answer, file, end)
        except urllib.error.HTTPError as e:
            if e.code == http.client.NOT_FOUND:
                return False
            raise Silent from e
        except (OSError, http.client.HTTPException) as e:
            raise Silent from e
        return True


class Release(Web):
    """The files of a release; TAG "" = the latest."""

    def __init__(self, repository: str, tag: str = "") -> None:
        super().__init__(f"{SERVER}/{repository}/releases/" + (f"download/{tag}" if tag else "latest/download"))


Source = Folder | Web


def get_signed(source: Source, name: str, target: Path, keys: Sequence[signed.Key]) -> bool:
    """NAME with its signatures beside it, for signed.verify. The post-quantum one only with a key to check it."""
    signed.forget(target)
    if not source.get(name, target):
        return False
    source.get(f"{name}.sig", Path(f"{target}.sig"))
    try:
        checked = any(key.post_quantum for key in keys)
    except OSError:  # a key not read now: signed.verify says so
        checked = True
    if checked:
        source.get(f"{name}.mldsa", Path(f"{target}.mldsa"))
    return True


@dataclass(frozen=True)
class Index:
    version: str
    package: str
    sha256: str
    major: str
    security_since: str

    @classmethod
    def read(cls, file: Path) -> "Index | None":
        """None = a file that is no index."""
        lines = conf.parse(files.read(file))

        def version(key: str) -> str:
            return lines[key] if VERSION.fullmatch(lines.get(key, "")) else ""

        index = cls(
            version("version"), version("file"), lines.get("sha256", ""), version("major"), version("security_since")
        )
        good = index.version and index.package.endswith(".tar.gz") and re.fullmatch(r"[0-9a-f]{64}", index.sha256)
        return index if good else None

    def is_of(self, package: Path) -> bool:
        """PACKAGE is here, whole, the one the index names."""
        try:
            with package.open("rb") as f:
                return hashlib.file_digest(f, "sha256").hexdigest() == self.sha256
        except OSError:
            return False


def unpack(package: Path, folder: Path) -> bool:
    """FOLDER is there only when it is whole and on the disk: after a power cut the next start may run what is in it."""
    new, old = Path(f"{folder}.new"), Path(f"{folder}.old")
    for left in (new, old):
        shutil.rmtree(left, ignore_errors=True)
    try:
        new.mkdir(parents=True)
        with tarfile.open(package) as tar:
            tar.extractall(new, filter="tar")
        os.sync()
        # the one of an earlier try goes only now: an armed resume may be waiting for it (lib/resume.sh)
        if folder.exists():
            folder.rename(old)
        new.rename(folder)
    except (OSError, EOFError, tarfile.TarError):
        shutil.rmtree(new, ignore_errors=True)
        return False
    shutil.rmtree(old, ignore_errors=True)
    return True
