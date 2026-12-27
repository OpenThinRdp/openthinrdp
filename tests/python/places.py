"""The folders of a test, and the files of the product moved into them."""

import tempfile
import unittest
from pathlib import Path


def folder_of(test: unittest.TestCase) -> Path:
    """A folder of the test, removed when it ends."""
    return Path(test.enterContext(tempfile.TemporaryDirectory()))


def under(folder: Path, module: object, **places: str) -> list[tuple[object, str, Path]]:
    """Where MODULE keeps its files, moved into FOLDER: name in the module -> path in the folder."""
    return [(module, name, folder / path) for name, path in places.items()]
