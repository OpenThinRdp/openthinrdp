"""The folders of a test, and the files of the product moved into them."""

import os
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock


def folder_of(test: unittest.TestCase) -> Path:
    """A folder of the test, removed when it ends."""
    return Path(test.enterContext(tempfile.TemporaryDirectory()))


def under(folder: Path, module: object, **places: str) -> list[tuple[object, str, Path]]:
    """Where MODULE keeps its files, moved into FOLDER: name in the module -> path in the folder."""
    return [(module, name, folder / path) for name, path in places.items()]


def programs(test: unittest.TestCase, folder: Path, then: str) -> Callable[[str, str], None]:
    """FOLDER first in the PATH, before THEN, while the test runs; the answer writes a program of ours there."""
    patcher = mock.patch.dict(os.environ, {"PATH": f"{folder}:{then}"})
    patcher.start()
    test.addCleanup(patcher.stop)

    def program(name: str, text: str) -> None:
        (folder / name).write_text(f"#!/bin/sh\n{text}\n")
        (folder / name).chmod(0o700)

    return program
