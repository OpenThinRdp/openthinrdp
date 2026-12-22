"""The X server and what stands beside it: the window manager, the keyboard, NumLock."""
import asyncio
import contextlib
import os
import secrets
import struct
import time
from pathlib import Path

from .. import client
from ..events import event

DISPLAY = ":0"
READY = 120                 # seconds: a slow graphics card
AGAIN = 10                  # seconds before systemd may start the kiosk again: a start a second would never end
ANY_NAME = 0xFFFF           # FamilyWild: the key is good whatever the name of the device becomes
COOKIE = b"MIT-MAGIC-COOKIE-1"


class NoScreen(Exception):
    """X did not start."""


def key(file: Path) -> None:
    """The key of X, for its programs too (XAUTHORITY); ~/.Xauthority leads to it for what root starts as the kiosk."""
    parts = (b"", b"", COOKIE, secrets.token_bytes(16))
    new = file.with_suffix(".new")
    new.touch(0o600)
    new.write_bytes(struct.pack(">H", ANY_NAME) + b"".join(struct.pack(">H", len(part)) + part for part in parts))
    new.replace(file)
    link = Path.home() / ".Xauthority"
    link.unlink(missing_ok=True)
    link.symlink_to(file)


def screen(what: str) -> None:
    """The boot picture lets go of the screen right before X, and ends when X is there: never the black console between them."""
    with contextlib.suppress(client.Refused):
        client.ask(f"screen.{what}")


async def start() -> asyncio.subprocess.Process:
    """Xorg, once it takes connections. It writes its number on the descriptor given (-displayfd) at that moment."""
    authority = Path(os.environ["XDG_RUNTIME_DIR"]) / "Xauthority"
    key(authority)
    os.environ.update(DISPLAY=DISPLAY, XAUTHORITY=str(authority))
    await asyncio.to_thread(screen, "release")
    reading, writing = os.pipe()
    server = await asyncio.create_subprocess_exec(
        "/usr/lib/xorg/Xorg", DISPLAY, "vt1", "-keeptty", "-background", "none", "-nolisten", "tcp", "-noreset", "-auth", str(authority),
        "-displayfd", str(writing), pass_fds=[writing])
    os.close(writing)
    with open(reading, "rb") as ready:
        said = asyncio.StreamReader()
        await asyncio.get_running_loop().connect_read_pipe(lambda: asyncio.StreamReaderProtocol(said), ready)
        try:
            async with asyncio.timeout(READY):
                if not await said.readline():
                    raise NoScreen(f"the X server ended at its start (code {await server.wait()})")
        except TimeoutError:
            raise NoScreen(f"no X server after {READY} s") from None
    await asyncio.gather(asyncio.to_thread(screen, "quit"), stay_on())
    return server


async def window_manager(settings: Path) -> None:
    """Openbox, started again if it ends: at once if it had run for a while, later each time if it keeps ending."""
    pause = 1
    while True:
        started = time.monotonic()
        openbox = await asyncio.create_subprocess_exec("openbox", "--config-file", str(settings),
                                                       stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        await openbox.wait()
        if time.monotonic() - started >= 60:
            pause = 1
        elif pause == 1:
            event("Openbox ended within a minute of its start: started again, after a longer wait each time (up to 60 s)")
        await asyncio.sleep(pause)
        pause = min(pause * 2, 60)


async def output(*command: str) -> str:
    """What a program prints; "" when it is not there."""
    try:
        process = await asyncio.create_subprocess_exec(*command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    except OSError:
        return ""
    return (await process.communicate())[0].decode(errors="replace")


async def quietly(*command: str) -> None:
    """A program whose failure changes nothing that matters."""
    await output(*command)


async def stay_on() -> None:
    """The monitors never go dark by themselves; X forgets it when one is connected."""
    await quietly("xset", "s", "off", "-dpms", "s", "noblank")
