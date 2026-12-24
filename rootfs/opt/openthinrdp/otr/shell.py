"""The programs of Debian on the device."""

import asyncio
import os
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

from . import files


LONGEST = 300  # seconds a program asked for its output may take


def output(*command: str | Path, timeout: float | None = LONGEST, env: Mapping[str, str] | None = None) -> str:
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


def succeeds(*command: str | Path, timeout: float | None = None) -> bool:
    try:
        done = subprocess.run(
            command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def active(unit: str) -> bool:
    return succeeds("systemctl", "is-active", "-q", unit)


def apart(unit: str, *command: str | Path, options: Sequence[str] = ()) -> bool:
    """COMMAND started in a unit of its own: a child of a service ends with it. OPTIONS are of systemd-run."""
    return succeeds("systemd-run", "--collect", "--no-block", "--quiet", f"--unit={unit}", *options, *command)


async def answer(*command: str | Path, seconds: float | None = LONGEST) -> str:
    """output() while the others go on."""
    return await asyncio.to_thread(output, *command, timeout=seconds)
