"""The logs of FreeRDP kept on the device when the settings ask for it (RDP_LOG_ARCHIVE): one compressed file a run of
FreeRDP, what is known of the run in its first line, never a password. They go by their age, then the oldest until the
rest fit their space. Written by the kiosk in a folder of its own; the diagnostics take the newest ones."""

import asyncio
import gzip
import json
import time
from collections.abc import Mapping
from pathlib import Path

from .. import conf, events, files, paths
from ..freerdp import Client
from ..health import bundle

DAYS, SPACE = 30, 100  # unless RDP_LOG_DAYS and RDP_LOG_MB say otherwise; MiB
MOST_READ = 10_000_000  # bytes of one log, its end


def folder() -> Path:
    """Made by apply, for the kiosk account."""
    return paths.LOG / paths.FREERDP_LOGS


def _write(log: Path, secret: str, about: Mapping[str, object]) -> None:
    now = time.time_ns()
    end = now / 1e9
    start = end - float(str(about.get("seconds", 0)))
    stamp = "%Y-%m-%d %H:%M:%S %z"
    times = {"start": time.strftime(stamp, time.localtime(start)), "end": time.strftime(stamp, time.localtime(end))}
    said = bundle.tail(log, MOST_READ)
    if secret:
        said = said.replace(secret, "(removed)")
    text = f"{json.dumps({**times, **about})}\n{bundle.redact(said)}"
    # the names sort as the runs ended, across daylight saving time too
    name = f"{time.strftime('%Y%m%d-%H%M%S', time.gmtime(end))}-{now % 10**9:09d}.log.gz"
    files.write(folder() / name, gzip.compress(files.to_bytes(text)), 0o640)


def prune(days: int, space: int) -> None:
    """Older than DAYS, or beyond SPACE MiB counted from the newest: gone."""
    kept = 0
    for file in sorted(folder().glob("*.log.gz*"), reverse=True):  # the names start with the time they ended
        kept += file.stat().st_size
        if kept > space * 1024 * 1024 or not files.younger(file, days * 86400):
            file.unlink(missing_ok=True)


def _keep(settings: conf.Layers, log: Path, secret: str, about: Mapping[str, object]) -> None:
    if settings.get("RDP_LOG_ARCHIVE") == "on":
        _write(log, secret, about)
    prune(settings.number("RDP_LOG_DAYS", DAYS), settings.number("RDP_LOG_MB", SPACE))


async def keep(settings: conf.Layers, freerdp: Client, secret: str, about: Mapping[str, object]) -> None:
    """A run of FREERDP has ended: its log, SECRET left out. Switched off again, what was kept still goes by age."""
    if not freerdp.process or not folder().is_dir():  # never started: the log is that of the run before
        return
    try:
        await asyncio.to_thread(_keep, settings, freerdp.log, secret, about)
    except OSError as why:  # a full disk never ends a session
        events.event(f"log of FreeRDP not archived: {why}")
