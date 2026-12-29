"""The badge readers. Most of them are keyboards that type the number of the badge and Enter: taken for the kiosk alone,
their keys reach nobody else, so a badge shown during a session never types into a program of Windows."""

import asyncio
import contextlib
import fcntl
import os
import re
import struct
from collections.abc import Iterator
from pathlib import Path

from .. import events, uevents, x11

INPUT = Path("/sys/class/input")
REFUSED_SAID = 5  # seconds in a row
GRAB = 0x40044590  # EVIOCGRAB
EVENT = struct.Struct("llHHi")  # input_event
KEY, PRESSED = 1, 1
NAMES = re.compile(r"rfid|id ?card|ic ?reader|id&ic|badge|125 ?khz|13\.56 ?mhz", re.IGNORECASE)
# a whole keyboard with a reader in it: by its id only
NOT_NAMES = re.compile(r"keyboard|tastiera|clavier|teclado|toetsenbord", re.IGNORECASE)
# a reader types as an American keyboard; the last row is the keypad. One line each.
KEYS = {
    first + n: letter
    for first, letters in ((2, "1234567890"), (16, "qwertyuiop"), (30, "asdfghjkl"), (44, "zxcvbnm"))
    for n, letter in enumerate(letters)
}
KEYS |= dict(zip((79, 80, 81, 75, 76, 77, 71, 72, 73, 82), "1234567890"))
ENTER = (28, 96)
SHORTEST, LONGEST = 4, 64  # a shorter number is a stray key


def numbers(typed: list[str], data: bytes) -> Iterator[str]:
    """The numbers complete with DATA; TYPED keeps the keys of the one under way."""
    for _, _, kind, code, value in EVENT.iter_unpack(data[: len(data) - len(data) % EVENT.size]):
        if (kind, value) != (KEY, PRESSED):
            continue
        if code in ENTER:
            if len(typed) >= SHORTEST:
                yield "".join(typed)
            typed.clear()
        elif code in KEYS and len(typed) < LONGEST:
            typed.append(KEYS[code])


def is_reader(device: Path, ids: set[str]) -> bool:
    """IDS (vendor:product) are the readers the settings name; without any, those that call themselves so."""

    def said(name: str) -> str:
        with contextlib.suppress(OSError):
            return (device / name).read_text().strip()
        return ""

    if ids:
        return f"{said('id/vendor')}:{said('id/product')}".lower() in ids
    name = said("name")
    return bool(NAMES.search(name)) and not NOT_NAMES.search(name)


class Readers:
    def __init__(self, ids: str, shown: "asyncio.Queue[str]") -> None:
        self.ids, self.shown = set(ids.lower().split()), shown
        self.taken: dict[Path, int] = {}
        self.refused: dict[Path, int] = {}  # the tries of one that could not be taken

    async def watch(self) -> None:
        """Every reader plugged in, now or later, until cancelled."""
        with uevents.Changes("input") as plugged:
            try:
                while True:
                    await self._next_look(plugged)
            finally:
                for node in list(self.taken):
                    self._leave(node)

    async def _next_look(self, plugged: uevents.Changes) -> None:
        wait = None if self._take() else 1  # just plugged in: its permissions come a moment after it
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(wait):
                await plugged.next()

    def _take(self) -> bool:
        """False = one could not be taken yet."""
        nodes = [
            Path("/dev/input") / event.name for event in INPUT.glob("event*") if is_reader(event / "device", self.ids)
        ]
        for node in nodes:
            if node in self.taken:
                continue
            try:
                self._grab(node)
            except OSError as e:
                self.refused[node] = self.refused.get(node, 0) + 1
                if self.refused[node] == REFUSED_SAID:  # the first ones: its permissions are still to come
                    events.event(f"badge reader {node.name} cannot be taken ({e.strerror}): tried again every second")
        return all(node in self.taken for node in nodes)

    def _grab(self, node: Path) -> None:
        reader = os.open(node, os.O_RDONLY | os.O_NONBLOCK)
        try:
            fcntl.ioctl(reader, GRAB, 1)
        except OSError:
            os.close(reader)
            raise
        self.taken[node] = reader
        asyncio.get_running_loop().add_reader(reader, self._read, node, [])

    def _read(self, node: Path, typed: list[str]) -> None:
        try:
            data = os.read(self.taken[node], EVENT.size * 64)
        except OSError:  # unplugged
            self._leave(node)
            return
        for number in numbers(typed, data):
            x11.wake()  # its keys never reach X
            self.shown.put_nowait(number)

    def _leave(self, node: Path) -> None:
        reader = self.taken.pop(node)
        asyncio.get_running_loop().remove_reader(reader)
        os.close(reader)
