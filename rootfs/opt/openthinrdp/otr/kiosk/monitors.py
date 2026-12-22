"""The monitors: which one shows what, and where. Asked to X and told to X with xrandr."""
import asyncio
import contextlib
import re
from dataclasses import dataclass, field

from .. import uevents
from ..conf import Layers
from ..events import event

OUTPUT = re.compile(r"(\S+) connected (primary )?(?:(\d+)x(\d+)\+(\d+)\+(\d+))?")
MODE = re.compile(r"\s+(\d+x\d+)\s(.*)")
DEPTH = re.compile(r"\tmax bpc: (\d+)\s*\n\s*range: \((\d+), *(\d+)\)")
DARK_AGAIN = 60         # seconds: a monitor that stays without a picture is tried again


@dataclass
class Monitor:
    """A connected one. Its number for the settings is its place in the list of X: the order of the connectors, always the same."""
    name: str
    primary: bool = False
    place: tuple[int, int] | None = None                # None = it shows nothing
    width: int = 0
    mode: str = ""
    preferred: str = ""
    modes: list[str] = field(default_factory=list)
    depth: tuple[int, int, int] | None = None           # bits per colour: now, least, most


def read(said: str) -> list[Monitor]:
    """From xrandr --prop."""
    found = []
    for block in re.split(r"\n(?=\S)", said):
        head = OUTPUT.match(block)
        if not head:
            continue
        name, primary, width, _, x, y = head.groups()
        monitor = Monitor(name, bool(primary), (int(x), int(y)) if width else None, int(width or 0))
        for mode, rates in MODE.findall(block):
            monitor.modes.append(mode)
            if "*" in rates:
                monitor.mode = mode
            if "+" in rates and not monitor.preferred:
                monitor.preferred = mode
        if depth := DEPTH.search(block):
            monitor.depth = (int(depth[1]), int(depth[2]), int(depth[3]))
        found.append(monitor)
    return found


def same_picture(monitors: list[Monitor]) -> bool:
    """X puts them side by side at its start, or all in one place when their modes do not fit together."""
    places = [m.place for m in monitors if m.place]
    return len(set(places)) < len(places)


def row(monitors: list[Monitor], order: str) -> list[Monitor]:
    """From left to right: those named in DISPLAY_ORDER (2,1), then the others as X would put them."""
    named = [monitors[int(n) - 1] for n in re.findall(r"\d", order) if 0 < int(n) <= len(monitors)]
    return list({m.name: m for m in [*named, *monitors]}.values())


def wanted(monitors: list[Monitor], settings: Layers) -> list[str]:
    """The arguments of xrandr that make the monitors as the settings say; none = they are."""
    resolution, order, main = (settings.get(f"DISPLAY_{key}") for key in ("RESOLUTION", "ORDER", "PRIMARY"))
    first = monitors[int(main) - 1].name if main.isdigit() and 0 < int(main) <= len(monitors) else ""
    line, changes, before = row(monitors, order), [], ""
    beside = bool(order) or not same_picture(monitors)
    for monitor in line:
        mode = resolution if resolution in monitor.modes else monitor.preferred
        todo = ["--mode", mode] if mode and mode != monitor.mode else []
        if first == monitor.name and not monitor.primary:
            todo.append("--primary")
        if (bits := settings.get("DISPLAY_MAX_BPC")).isdigit() and monitor.depth:
            now, least, most = monitor.depth
            if (depth := min(max(int(bits), least), most)) != now:
                todo += ["--set", "max bpc", str(depth)]
        if todo:
            changes += ["--output", monitor.name, *todo]
    stand = [m.name for m in sorted((m for m in monitors if m.place), key=lambda m: m.place or (0, 0))]
    if beside and (changes or stand != [m.name for m in line]):
        for monitor in line:
            changes += ["--output", monitor.name, *(["--right-of", before] if before else ["--pos", "0x0"])]
            before = monitor.name
    return changes


async def xrandr(*arguments: str) -> str:
    process = await asyncio.create_subprocess_exec("xrandr", *arguments, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    said, _ = await process.communicate()
    return said.decode(errors="replace")


class Monitors:
    """The monitors kept as the settings say."""

    def __init__(self, settings: Layers) -> None:
        self.settings = settings
        self.tried: list[str] = []

    async def arrange(self) -> list[Monitor]:
        monitors = read(await xrandr("--prop"))
        changes = wanted(monitors, self.settings)
        if changes:
            if changes != self.tried:           # one that never lights is tried again without a word
                event(f"screens: {' '.join(changes)}")
            await xrandr(*changes)
            monitors = read(await xrandr("--prop", "--current"))
        self.tried = changes
        return monitors

    async def watch(self) -> None:
        """A monitor plugged in, or that wakes up late, gets its picture."""
        plugged = uevents.Changes("drm")
        while True:
            dark = any(m.place is None for m in await self.arrange())
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(DARK_AGAIN if dark else None):
                    await plugged.next()
