"""The commands a module runs, written down in order; what each answers is said by the test."""

import subprocess
from collections.abc import Callable

from otr import conf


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
