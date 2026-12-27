"""The commands a module runs, written down in order; what each answers is said by the test."""

import contextlib
import subprocess
import unittest
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any, TypeVar

import fakes
import places
from otr import conf

T = TypeVar("T")
A = TypeVar("A")


class Commands:
    """Stands for "run": every command as one line. ANSWERS: the start of a line -> (exit code, output)."""

    def __init__(self, answers: dict[str, tuple[int, str]] | None = None) -> None:
        self.lines: list[str] = []
        self.answers = answers or {}
        self.also: Callable[[str], None] = lambda _line: None

    def __call__(self, *command: object, **_: object) -> subprocess.CompletedProcess[str]:
        line = " ".join(str(word) for word in command)
        self.lines.append(line)
        self.also(line)
        code, out = next((a for start, a in self.answers.items() if line.startswith(start)), (0, ""))
        return subprocess.CompletedProcess(line, code, out, "")


_LAYERS = conf.Layers  # kept from before a test replaces it


def settings(values: dict[str, str]) -> conf.Layers:
    """These settings alone, also while conf.Layers is replaced."""
    made = _LAYERS(())
    made.layers = [values]
    return made


class Recorded(unittest.TestCase):
    """A room of its own, with what was run, said in the events and checked."""

    def setUp(self) -> None:
        self.room = places.folder_of(self)
        self.ran = Commands()
        self.events: list[str] = []
        self.checked: list[str] = []

    def patch(self, *replaced: tuple[object, str, object]) -> None:
        fakes.patch_all(self, replaced)


def never_free(asked: list[float]) -> Callable[[Path, float], AbstractContextManager[bool]]:
    """A lock that somebody else keeps: how long it was waited for goes in ASKED."""

    @contextlib.contextmanager
    def locked(_: Path, wait: float) -> Iterator[bool]:
        asked.append(wait)
        yield False

    return locked


def tpm_that_reads_only_new(action: str, *arguments: str, data: bytes = b"") -> bytes | None:
    """A TPM that seals, and reads back only what it has just sealed: what was there stays closed."""
    if action == "encrypt":
        Path(arguments[-1]).write_bytes(data)
        return b""
    file = Path(arguments[-2])
    return file.read_bytes() if file.suffix == ".new" else None


def noted(into: list[T], item: T, answer: A) -> A:
    """For a stand-in written as a lambda: ITEM is noted, and ANSWER is what it answers."""
    into.append(item)
    return answer


def in_turn(*steps: Callable[[], object]) -> None:
    """For a stand-in written as a lambda that does more than one thing."""
    for step in steps:
        step()


def keywords(given: Mapping[str, object]) -> dict[str, Any]:
    """GIVEN from a table, passed as keywords: mypy cannot tell which names are in it."""
    return dict(given)


def positional(given: Iterable[object]) -> list[Any]:
    """GIVEN from a table, passed in order: mypy cannot tell the type of each place."""
    return list(given)


def stand_in(fake: object) -> Any:
    """FAKE where a real object is asked for: it has what the code under test uses of it."""
    return fake
