"""Files read as text whatever their bytes are, and written whole or not at all."""

import contextlib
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


def lock(f: IO[Any], wait: float) -> bool:
    """The lock of F taken, tried for WAIT seconds; it goes when F is closed."""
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
    """One program at a time; False when another still holds the lock of PATH after WAIT seconds."""
    with open(path, "a", encoding="ascii") as f:  # what it holds is not ours to clear
        yield lock(f, wait)


def write(path: Path, content: str | bytes, mode: int = 0o644) -> None:
    """The file with the new content, on the disk before it takes the place of the old one. OSError: the old one is
    there."""
    fd, new = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content if isinstance(content, bytes) else to_bytes(content))
            f.flush()
            os.fchmod(f.fileno(), mode)
            os.fsync(f.fileno())
        os.replace(new, path)
    except OSError:
        os.unlink(new)
        raise


def sync(*paths: Path) -> None:
    """On the disk now: files other programs wrote, and for a folder the names in it."""
    for path in paths:
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def update(path: Path, text: str, mode: int = 0o644) -> bool:
    """write(), only when the file does not hold TEXT yet; its folder made if need be. True: written."""
    if read(path) == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    write(path, text, mode)
    return True
