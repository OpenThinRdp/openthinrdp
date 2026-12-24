"""The settings files: KEY=value lines; of the device, of the organization, of the project, the first that has a key
wins."""

import re
from collections.abc import Iterable
from pathlib import Path

from . import files, paths

REPORT_LEAST, REPORT_USUAL, REPORT_MOST = 2, 5, 30  # minutes between two reports
LINE = re.compile(r"([A-Za-z0-9_]+)=(.*)")


def parse(text: str | None) -> dict[str, str]:
    """The first line of each key, its value as written (without the CR of Windows)."""
    found: dict[str, str] = {}
    for line in (text or "").split("\n"):
        m = LINE.fullmatch(line.replace("\r", ""))
        if m:
            found.setdefault(m[1], m[2])
    return found


class Layers:
    """The settings in use."""

    def __init__(self, layers: Iterable[Path] = (paths.CONF, paths.SITE, paths.DEFAULTS)) -> None:
        self.layers = [parse(files.read(f)) for f in layers]

    @staticmethod
    def _first(layers: list[dict[str, str]], key: str) -> str:
        return next((layer[key].strip(" ") for layer in layers if key in layer), "")

    def get(self, key: str) -> str:
        return self._first(self.layers, key)

    def number(self, key: str, otherwise: int) -> int:
        """OTHERWISE when the value is no number, or one of more than six digits."""
        value = self.get(key)
        return int(value) if value.isdecimal() and value.isascii() and len(value) <= 6 else otherwise

    def report_minutes(self) -> int:
        """How often the status is sent."""
        minutes = self.number("REPORT_INTERVAL", REPORT_USUAL)
        return minutes if REPORT_LEAST <= minutes <= REPORT_MOST else REPORT_USUAL

    def base(self, key: str) -> str:
        """The value without the device's own file."""
        return self._first(self.layers[1:], key)

    def default(self, key: str) -> str:
        return self._first(self.layers[-1:], key)

    def without(self, keys: Iterable[str]) -> "Layers":
        """The same settings as if the device had no line of its own for KEYS."""
        other = Layers(())
        other.layers = [{k: v for k, v in self.layers[0].items() if k not in set(keys)}, *self.layers[1:]]
        return other

    @property
    def device(self) -> dict[str, str]:
        return self.layers[0]

    def decided(self, key: str) -> bool:
        """The device or its organization has a line for the key, even an empty one."""
        return any(key in layer for layer in self.layers[:-1])

    @property
    def keys(self) -> list[str]:
        """Every setting there is, in the order of the defaults; the name of the device first (it is not in a file)."""
        return ["HOSTNAME", *(k for k in self.layers[-1] if k[0].isupper() and k == k.upper())]
