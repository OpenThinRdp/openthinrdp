"""The X server."""

import asyncio
import contextlib
import os
import secrets
import struct
from pathlib import Path

from .. import client, paths, shell

READY = 120  # seconds: a slow graphics card
AGAIN = 10  # seconds before systemd may start the kiosk again: a start a second would never end
ANY_NAME = 0xFFFF  # FamilyWild: the key is good whatever the name of the device becomes
COOKIE = b"MIT-MAGIC-COOKIE-1"
XORG = "/usr/lib/xorg/Xorg"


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
    """The boot picture lets go of the screen right before X, and ends when X is there: never the black console between
    them."""
    with contextlib.suppress(client.Refused):
        client.ask(f"screen.{what}")


async def start() -> asyncio.subprocess.Process:
    """Xorg, once it takes connections. It writes its number on the descriptor given (-displayfd) at that moment."""
    authority = Path(os.environ["XDG_RUNTIME_DIR"]) / "Xauthority"
    key(authority)
    os.environ.update(DISPLAY=paths.DISPLAY, XAUTHORITY=str(authority))
    await asyncio.to_thread(screen, "release")
    reading, writing = os.pipe()
    server = await asyncio.create_subprocess_exec(
        XORG,
        paths.DISPLAY,
        "vt1",
        "-keeptty",
        "-background",
        "none",
        "-nolisten",
        "tcp",
        "-noreset",
        "-auth",
        str(authority),
        "-displayfd",
        str(writing),
        pass_fds=[writing],
    )
    os.close(writing)
    said = asyncio.StreamReader()
    ready, _ = await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(said),
        open(reading, "rb"),  # noqa: ASYNC230, SIM115 - a pipe: the transport owns and closes it
    )
    try:
        async with asyncio.timeout(READY):
            if not await said.readline():
                raise NoScreen(f"the X server ended at its start (code {await server.wait()})")
    except TimeoutError:
        raise NoScreen(f"no X server after {READY} s") from None
    finally:
        ready.close()
    await asyncio.gather(asyncio.to_thread(screen, "quit"), stay_on())
    return server


async def go_dark() -> None:
    """The monitors asleep now (DPMS), where they can; still never by themselves. The next input wakes them."""
    await shell.answer("xset", "dpms", "0", "0", "0", "+dpms", "dpms", "force", "off")


async def stay_on() -> None:
    """The monitors never go dark by themselves; X forgets it when one is connected."""
    await shell.answer("xset", "s", "off", "-dpms", "s", "noblank")
