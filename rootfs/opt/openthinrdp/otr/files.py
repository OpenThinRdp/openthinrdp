"""Files read as text whatever their bytes are, and written whole or not at all."""

import contextlib
import errno
import fcntl
import os
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import IO, Any

ENCODING = "utf-8"
ERRORS = "surrogateescape"  # a byte that is not UTF-8 comes back out as it went in


def to_bytes(text: str) -> bytes:
    return text.encode(ENCODING, ERRORS)


def read(path: Path) -> str | None:
    """The text of a file, None when there is none to read."""
    try:
        return path.read_bytes().decode(ENCODING, ERRORS)
    except OSError:
        return None


def lines(text: str | None) -> list[str]:
    """The lines of a file of ours, of the folder or of what was typed: they end at LF or CR LF alone. str.splitlines()
    also cuts at U+2028, U+0085, FF and others, which a value may hold: one line of it would become several."""
    found = (text or "").replace("\r\n", "\n").split("\n")
    return found if found[-1] else found[:-1]


def value(path: Path) -> str:
    """What a file of one value holds, without the spaces and the line end around it; "" when there is none."""
    return (read(path) or "").strip()


def held(path: Path) -> bool:
    """Another program works under the lock of this file. The lock goes with its program, however it ends."""
    try:
        with path.open("rb") as f:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        pass
    return False


def take(f: IO[Any], wait: float) -> bool:
    """The lock of F taken, tried for WAIT seconds."""
    end = time.monotonic() + wait
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            if time.monotonic() >= end:
                return False
            time.sleep(0.2)


@contextlib.contextmanager
def locked(path: Path, wait: float) -> Iterator[bool]:
    """One program at a time; False when another still holds the lock of PATH after WAIT seconds. Only its owner can
    open it: who can read a lock file can hold it, and make root wait."""
    # "a": what it holds is not ours to clear
    with open(path, "a", encoding="ascii", opener=lambda name, flags: os.open(name, flags, 0o600)) as f:
        os.fchmod(f.fileno(), 0o600)  # one made by an older version was open to all
        yield take(f, wait)


@contextlib.contextmanager
def shown(path: Path) -> Iterator[None]:
    """held(PATH) is True for everybody while we are in here. It keeps no two of us apart (locked does): who can read
    the file could hold it, so nobody waits for it."""
    with open(path, "a", encoding="ascii") as f:
        os.fchmod(f.fileno(), 0o644)
        take(f, 1)  # a second: somebody asking held() right now
        yield


def sync(path: Path) -> None:
    """What PATH holds (a file, or the names in a folder) is on the disk."""
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def replace(new: Path, path: Path) -> None:
    """NEW takes the place of PATH, on the disk before it does, and its new name after: a power cut leaves one of the
    two, whole."""
    sync(new)
    os.replace(new, path)
    with contextlib.suppress(OSError):  # a share may not sync a folder
        sync(path.parent)


def write(path: Path, content: str | bytes, mode: int = 0o644) -> None:
    """The file with the new content, on the disk before it takes the place of the old one. OSError: the old one is
    there."""
    fd, new = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content if isinstance(content, bytes) else to_bytes(content))
            os.fchmod(f.fileno(), mode)
        replace(Path(new), path)
    except OSError:
        Path(new).unlink(missing_ok=True)
        raise


def write_mountable(path: Path, text: str) -> None:
    """write() for a file something may be mounted on (/etc/hosts, resolv.conf): only then in place."""
    try:
        write(path, text)
    except OSError as e:
        if e.errno not in (errno.EBUSY, errno.EXDEV):
            raise
        path.write_bytes(to_bytes(text))


def update(path: Path, text: str, mode: int = 0o644) -> bool:
    """write(), only when the file does not hold TEXT yet; its folder made if need be. True: written."""
    if read(path) == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    write(path, text, mode)
    return True
