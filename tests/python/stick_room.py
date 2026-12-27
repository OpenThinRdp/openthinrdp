"""What the tests of test_stick*.py share."""

import subprocess
from pathlib import Path

from otr.install import keep

HERE = "4c4c4544-0042-3510-8051-b4c04f4a1234"


SHARED = keep.SHARED_UUID


MINE = keep.Machine(HERE, frozenset({"00:11:22:cc:dd:ee"}))


def says(table: dict[str, str], broken: str = "") -> object:
    """The programs that read: what each prints, by its name or its second word; BROKEN fails."""

    def run(*command: object, **_: object) -> "subprocess.CompletedProcess[str]":
        words = [str(word) for word in command]
        if words[0] == broken:
            return subprocess.CompletedProcess(words, 1, "", f"{broken}: broken")
        said = table.get(words[0], table.get(words[-1], table.get(words[1], "")))
        return subprocess.CompletedProcess(words, 0, said, "")

    return run


def put(root: Path, name: str, text: str = "x\n") -> None:
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text)
