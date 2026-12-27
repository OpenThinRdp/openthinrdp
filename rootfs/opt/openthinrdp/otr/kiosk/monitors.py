"""The monitors: which one shows what, and where. Asked to X and told to X with xrandr."""

import asyncio
import contextlib
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from .. import events, files, shell, uevents
from ..conf import Layers
from .xserver import stay_on

OUTPUT = re.compile(r"(\S+) connected (primary )?(?:(\d+)x(\d+)\+(\d+)\+(\d+))?")
MODE = re.compile(r"\s+(\d+x\d+)\s(.*)")
DEPTH = re.compile(r"\tmax bpc: (\d+)\s*\n\s*range: \((\d+), *(\d+)\)")
DARK_AGAIN = 60  # seconds: a monitor that stays without a picture is tried again


@dataclass
class Monitor:
    """A connected one. Its number for the settings is its place in the list of X: the order of the connectors, always
    the same."""

    name: str
    primary: bool = False
    place: tuple[int, int] | None = None  # None = it shows nothing
    width: int = 0
    mode: str = ""
    preferred: str = ""
    modes: list[str] = field(default_factory=list)
    depth: tuple[int, int, int] | None = None  # bits per colour: now, least, most


def _modes(monitor: Monitor, block: str) -> None:
    for mode, rates in MODE.findall(block):
        monitor.modes.append(mode)
        if "*" in rates:
            monitor.mode = mode
        if "+" in rates and not monitor.preferred:
            monitor.preferred = mode


def _monitor(block: str) -> Monitor | None:
    """One output of xrandr --prop; None: not one, or nothing plugged into it."""
    if not (head := OUTPUT.match(block)):
        return None
    name, primary, width, _, x, y = head.groups()
    monitor = Monitor(name, bool(primary), (int(x), int(y)) if width else None, int(width or 0))
    _modes(monitor, block)
    if depth := DEPTH.search(block):
        monitor.depth = (int(depth[1]), int(depth[2]), int(depth[3]))
    return monitor


def read(said: str) -> list[Monitor]:
    """From xrandr --prop."""
    return [monitor for block in re.split(r"\n(?=\S)", said) if (monitor := _monitor(block))]


def same_picture(monitors: list[Monitor]) -> bool:
    """X puts them side by side at its start, or all in one place when their modes do not fit together."""
    places = [m.place for m in monitors if m.place]
    return len(set(places)) < len(places)


def row(monitors: list[Monitor], order: str) -> list[Monitor]:
    """From left to right: those named in DISPLAY_ORDER (2,1), then the others as X would put them."""
    named = [monitors[int(n) - 1] for n in re.findall(r"\d", order) if 0 < int(n) <= len(monitors)]
    return list({m.name: m for m in [*named, *monitors]}.values())


def _changes_of(monitor: Monitor, resolution: str, primary: bool, bits: str) -> list[str]:
    """What xrandr has to change of one monitor."""
    mode = resolution if resolution in monitor.modes else monitor.preferred
    todo = ["--mode", mode] if mode and mode != monitor.mode else []
    if primary and not monitor.primary:
        todo.append("--primary")
    if files.digits(bits) and monitor.depth:
        now, least, most = monitor.depth
        if (depth := min(max(int(bits), least), most)) != now:
            todo += ["--set", "max bpc", str(depth)]
    return ["--output", monitor.name, *todo] if todo else []


def _placed(line: list[Monitor]) -> list[str]:
    """Side by side in the order of LINE, from the left."""
    places, before = [], ""
    for monitor in line:
        places += ["--output", monitor.name, *(["--right-of", before] if before else ["--pos", "0x0"])]
        before = monitor.name
    return places


def _main(monitors: list[Monitor], number: str) -> str:
    """The name of the monitor the settings call the main one by its NUMBER, "" for none."""
    return monitors[int(number) - 1].name if files.digits(number) and 0 < int(number) <= len(monitors) else ""


def _stand(monitors: list[Monitor]) -> list[str]:
    """The names, from left to right as they are now."""
    return [m.name for m in sorted((m for m in monitors if m.place), key=lambda m: m.place or (0, 0))]


def wanted(monitors: list[Monitor], settings: Layers) -> list[str]:
    """The arguments of xrandr that make the monitors as the settings say; none = they are."""
    resolution, order = settings.get("DISPLAY_RESOLUTION"), settings.get("DISPLAY_ORDER")
    first = _main(monitors, settings.get("DISPLAY_PRIMARY"))
    line, bits = row(monitors, order), settings.get("DISPLAY_MAX_BPC")
    changes = [word for m in line for word in _changes_of(m, resolution, first == m.name, bits)]
    beside = bool(order) or not same_picture(monitors)
    if beside and (changes or _stand(monitors) != [m.name for m in line]):
        changes += _placed(line)
    return changes


class Monitors:
    """The monitors kept as the settings say."""

    def __init__(self) -> None:
        self.connected: list[Monitor] = []  # as they were last put
        self.tried: list[str] = []
        self.arranging = asyncio.Lock()  # one asked later is put later, never under an older one

    async def arrange(self, settings: Layers) -> None:
        async with self.arranging:
            await self._arrange(settings)

    async def _arrange(self, settings: Layers) -> None:
        if not (said := await shell.answer("xrandr", "--prop")):
            return  # X did not answer: the monitors stay as they were last seen
        monitors = read(said)
        changes = wanted(monitors, settings)
        if changes:
            if changes != self.tried:  # one that never lights is tried again without a word
                events.event(f"screens: {' '.join(changes)}")
            await shell.answer("xrandr", *changes)
            monitors = read(await shell.answer("xrandr", "--prop", "--current"))
            await stay_on()
        self.tried, self.connected = changes, monitors

    async def watch(self, settings: Callable[[], Layers]) -> None:
        """A monitor plugged in, or that wakes up late, gets its picture, as SETTINGS say then."""
        with uevents.Changes("drm") as plugged:
            while True:
                await self.arrange(settings())
                await self._next_look(plugged)

    async def _next_look(self, plugged: uevents.Changes) -> None:
        dark = any(m.place is None for m in self.connected)
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(DARK_AGAIN if dark else None):
                await plugged.next()
