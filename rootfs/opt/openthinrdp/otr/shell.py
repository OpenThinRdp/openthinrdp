"""The programs of the device, and the functions of the shell libraries (lib/*.sh) not yet in Python."""

import asyncio
import os
import subprocess
from collections.abc import Mapping
from pathlib import Path

from . import files, paths


def call(
    libraries: str, code: str, *args: str, stdin: str = "", name: str = "otr"
) -> subprocess.CompletedProcess[bytes]:
    """CODE after sourcing LIBRARIES (names in lib/, with spaces). Secrets go in through stdin, never in the
    arguments."""
    source = "".join(f'. "{paths.HOME}/lib/{lib}.sh"; ' for lib in libraries.split())
    return subprocess.run(
        ["bash", "-c", source + code, name, *args], input=files.to_bytes(stdin), stdout=subprocess.PIPE, check=False
    )


def fields(libraries: str, code: str, *args: str) -> list[str]:
    """What CODE prints, cut at each NUL."""
    out = call(libraries, code, *args).stdout.decode(files.ENCODING, files.ERRORS)
    return out.split("\0")[:-1]


def output(*command: str | Path, timeout: float | None = None, env: Mapping[str, str] | None = None) -> str:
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
        return (
            subprocess.run(
                command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout, check=False
            ).returncode
            == 0
        )
    except (OSError, subprocess.TimeoutExpired):
        return False


async def answer(*command: str | Path, seconds: float | None = None) -> str:
    """output() while the others go on."""
    return await asyncio.to_thread(output, *command, timeout=seconds)
