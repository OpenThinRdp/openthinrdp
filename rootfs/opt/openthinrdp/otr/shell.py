"""The programs of Debian on the device."""

import asyncio
import contextlib
import os
import signal
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

from . import events, files

LONGEST = 300  # seconds a program asked for its output may take
MOST = 3600  # seconds of any other: an install, a new file system. No program is waited for longer
NOT_RUN = 127  # as a shell says it
CLOSING = 5  # seconds a program has to end before it is killed


def output(*command: str | Path, timeout: float = LONGEST, env: Mapping[str, str] | None = None) -> str:
    """What a program prints; "" when it is not there or takes too long. Its errors are not said."""
    try:
        done = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
            env={**os.environ, **env} if env else None,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.decode(files.ENCODING, files.ERRORS)


def code(*command: str | Path, timeout: float = MOST, quiet: bool = False) -> int:
    """The exit code of a program. What it says goes where ours goes, nowhere when QUIET, and then nothing is asked of
    it either. NOT_RUN: it could not be started, or took too long."""
    nowhere = subprocess.DEVNULL if quiet else None
    try:
        done = subprocess.run(command, stdin=nowhere, stdout=nowhere, stderr=nowhere, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return NOT_RUN
    return done.returncode


def run(*command: str | Path, stdin: str | None = None, timeout: float = LONGEST) -> subprocess.CompletedProcess[str]:
    """A program that may fail or be missing: its code and what it says (NOT_RUN: not started, or stopped after TIMEOUT,
    and then why as its errors)."""
    try:
        return subprocess.run(
            command, input=stdin, capture_output=True, text=True, errors=files.ERRORS, timeout=timeout, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as why:
        return subprocess.CompletedProcess(command, NOT_RUN, "", str(why))


def succeeds(*command: str | Path, timeout: float = MOST) -> bool:
    return code(*command, timeout=timeout, quiet=True) == 0


def _failed(command: Sequence[object], why: str = "") -> None:
    events.event(f"failed: {' '.join(map(str, command))}{why and f' ({why})'}")


def done(*command: str | Path) -> bool:
    """A program that has to work, a change of the system: when it does not, the events say it."""
    if succeeds(*command):
        return True
    _failed(command)
    return False


def checked(ran: subprocess.CompletedProcess[str]) -> bool:
    """done() for a program of run()."""
    if ran.returncode:
        _failed(ran.args, ([line for line in files.lines(ran.stderr) if line.strip()] or [""])[-1][:160])
    return not ran.returncode


def active(unit: str) -> bool:
    return succeeds("systemctl", "is-active", "-q", unit)


def apart(unit: str, *command: str | Path, options: Sequence[str] = ()) -> bool:
    """COMMAND started in a unit of its own: a child of a service ends with it. OPTIONS are of systemd-run."""
    return succeeds("systemd-run", "--collect", "--no-block", "--quiet", f"--unit={unit}", *options, *command)


async def answer(*command: str | Path, seconds: float = LONGEST) -> str:
    """output() while the others go on."""
    return await asyncio.to_thread(output, *command, timeout=seconds)


async def end(process: asyncio.subprocess.Process) -> None:
    """PROCESS, started in a session of its own, ends with all it started: asked, then killed."""
    for how in (signal.SIGTERM, signal.SIGKILL):
        with contextlib.suppress(ProcessLookupError, TimeoutError):
            os.killpg(process.pid, how)
            async with asyncio.timeout(CLOSING):
                await process.wait()
