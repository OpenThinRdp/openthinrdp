"""The people enrolled on this device, a folder each: whose it is (user), the fingerprint that names them (tag; none
when the user typed does) and the credential the TPM opens with the secret (opens.pub, opens.priv): the password, or
what the key asks (key.tss, with its cert.pem). NAME.new is one being enrolled, or waiting for its certificate."""

import contextlib
import re
import shutil
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .. import events, files
from . import FOLDER

PEOPLE = FOLDER / "p"
ID = re.compile(r"[a-z0-9]{1,32}")
NEW, OLD = ".new", ".old"  # being enrolled; the enrolment before, while its new one takes its place


@dataclass(frozen=True)
class Person:
    id: str
    kind: str  # cert, password
    user: str
    tag: str
    since: str

    @property
    def folder(self) -> Path:
        return PEOPLE / self.id


def _enrolled(folder: Path) -> Person | None:
    def holds(name: str) -> bool:
        return bool(files.read(folder / name))

    user, tag = files.value(folder / "user"), files.value(folder / "tag")
    if not (user and holds("opens.priv")):
        return None
    since = time.strftime(events.STAMP, time.localtime((folder / "user").stat().st_mtime))
    return Person(folder.name, "cert" if holds("cert.pem") else "password", user, tag, since)


def _in_place() -> Iterator[Path]:
    """The folders of those enrolled, not of one on the way in or out."""
    return (folder for folder in sorted(PEOPLE.glob("*/")) if folder.suffix not in (NEW, OLD))


def anybody() -> bool:
    """For who may not read what the folders hold (the kiosk): whether somebody is enrolled."""
    return any((folder / "user").is_file() for folder in _in_place())


def enrolled() -> list[Person]:
    return [person for folder in _in_place() if (person := _enrolled(folder))]


def find(tag: str, user: str) -> list[Person]:
    """Who has this fingerprint and this user, or the one that is given; nobody for neither. Several only by the user
    typed: two may sign in as one Windows user, each with their own PIN."""
    if not (tag or user):
        return []
    return [person for person in enrolled() if person.tag == tag and user.lower() in ("", person.user.lower())]


def taken(tag: str, ident: str) -> bool:
    """By another one, enrolled or being enrolled: the fingerprint would not tell them apart."""
    return bool(tag) and any(file.parent.stem != ident and files.value(file) == tag for file in PEOPLE.glob("*/tag"))


def readable(folder: Path) -> None:
    """A folder the kiosk goes through, to the key and the certificate its FreeRDP reads."""
    folder.mkdir(exist_ok=True)
    folder.chmod(0o755)


def waiting(ident: str) -> Path:
    return PEOPLE / f"{ident}{NEW}"


@contextlib.contextmanager
def new(ident: str, user: str, tag: str) -> Iterator[Path]:
    """The folder of one being enrolled; nothing is left of it after an error."""
    folder = waiting(ident)
    shutil.rmtree(folder, ignore_errors=True)
    for each in (PEOPLE, folder):
        readable(each)
    try:
        yield folder
        files.write(folder / "tag", f"{tag}\n", 0o600)
        files.write(folder / "user", f"{user}\n", 0o600)
        # what the programs of the TPM wrote too: else a power cut leaves somebody enrolled with an empty key
        files.sync(*folder.iterdir(), folder, PEOPLE, PEOPLE.parent, PEOPLE.parent.parent)
    except BaseException:
        shutil.rmtree(folder)
        raise


def done(ident: str) -> None:
    """Enrolled, in place of an enrolment before: set aside whole, removed when the new one is there."""
    there, before = PEOPLE / ident, PEOPLE / f"{ident}{OLD}"
    shutil.rmtree(before, ignore_errors=True)
    files.sync(waiting(ident))  # the certificate, when one came
    with contextlib.suppress(FileNotFoundError):
        there.rename(before)
    waiting(ident).rename(there)
    files.sync(PEOPLE)
    shutil.rmtree(before, ignore_errors=True)


def forget(ident: str) -> bool:
    """False: there was nobody."""
    each = (PEOPLE / ident, waiting(ident), PEOPLE / f"{ident}{OLD}")
    folders = [folder for folder in each if folder.is_dir()]
    for folder in folders:
        shutil.rmtree(folder)
    return bool(folders)
