"""An operation done by a program of the device, run as root."""

import os
import re
import selectors
import signal
import subprocess
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import cast

from .. import files, paths
from .fields import Check

GRACE = 10  # seconds a program has to put things back once told to stop
TOO_LONG = 124  # the code of a program stopped at its limit
CHUNK = 65536  # what a pipe holds: one read after the end takes all that is left


def _field_of(word: str) -> str:
    """The name of the field a word is as a whole ("{ids}" is "ids"); "" for any other word."""
    found = re.fullmatch(r"\{(\w+)\}", word)
    return found[1] if found else ""


@dataclass(frozen=True)
class Script:
    """The words of the command and its input, with the fields in braces. A field never becomes more than a word."""

    words: tuple[str, ...]
    fields: Mapping[str, Check] = field(default_factory=dict)
    typed: str = ""
    seconds: int = 60
    with_errors: bool = False  # what it says on its error output goes to the kiosk too, not to the journal

    def command(self, given: Mapping[str, object]) -> list[str]:
        command = [str(paths.HOME / self.words[0])]  # an absolute path stays as it is
        for word in self.words[1:]:
            value = given.get(_field_of(word))
            command += cast(list[str], value) if isinstance(value, list) else [word.format_map(given)]
        return command

    def run(self, given: Mapping[str, object], caller: Mapping[str, str]) -> Iterator[str]:
        """The lines it writes, as they come. Returns its exit code."""
        with subprocess.Popen(
            self.command(given),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env={**os.environ, **caller},
            stderr=subprocess.STDOUT if self.with_errors else None,
            start_new_session=True,
        ) as process:
            try:
                _type(process, self.typed.format_map(given))
                yield from lines(process, self.seconds)
                return process.wait()
            except subprocess.TimeoutExpired:
                return TOO_LONG
            finally:
                stop(process)


def _type(process: subprocess.Popen[bytes], text: str) -> None:
    assert process.stdin
    try:
        with process.stdin as f:
            f.write(files.to_bytes(text))
    except BrokenPipeError:
        pass  # it ended, or did not want it


def _ready(events: selectors.BaseSelector, end: float, process: subprocess.Popen[bytes], seconds: float) -> set[int]:
    """What can be read now; TimeoutExpired past END."""
    ready = {key.fd for key, _ in events.select(max(0.0, end - time.monotonic()))}
    if not ready:
        raise subprocess.TimeoutExpired(process.args, seconds)
    return ready


def _chunks(process: subprocess.Popen[bytes], ended: int, seconds: float) -> Iterator[bytes]:
    """The output of PROCESS as it comes; TimeoutExpired when it runs past SECONDS."""
    assert process.stdout
    end, output = time.monotonic() + seconds, process.stdout.fileno()
    os.set_blocking(output, False)
    with selectors.DefaultSelector() as events:
        events.register(output, selectors.EVENT_READ)
        events.register(ended, selectors.EVENT_READ)
        over = False
        while not over:
            over = ended in _ready(events, end, process, seconds)
            chunk = _available(output)
            if chunk == b"" and output in events.get_map():
                events.unregister(output)
            yield chunk or b""
            if not over and time.monotonic() >= end:  # one that never stops writing is always ready
                raise subprocess.TimeoutExpired(process.args, seconds)


def chunks(process: subprocess.Popen[bytes], seconds: float) -> Iterator[bytes]:
    """The output of PROCESS as it comes, until it ends; TimeoutExpired past SECONDS. A program it left behind may hold
    its output open: that one is not waited for."""
    ended = os.pidfd_open(process.pid)
    try:
        yield from _chunks(process, ended, seconds)
    finally:
        os.close(ended)


def lines(process: subprocess.Popen[bytes], seconds: float) -> Iterator[str]:
    """What PROCESS writes, line by line: chunks()."""
    rest = b""
    for chunk in chunks(process, seconds):
        *full, rest = (rest + chunk).split(b"\n")
        yield from map(_text, full)
    if rest:
        yield _text(rest)


def _available(output: int) -> bytes | None:
    """b"" = closed, None = nothing now."""
    try:
        return os.read(output, CHUNK)
    except BlockingIOError:
        return None


def _text(line: bytes) -> str:
    return line.decode(files.ENCODING, files.ERRORS)


def stop(process: subprocess.Popen[bytes]) -> None:
    """Still running (its limit, or an error here): asked to end, with all it started, then ended."""
    for how in (signal.SIGTERM, signal.SIGKILL):
        if process.poll() is not None:
            return
        os.killpg(process.pid, how)
        try:
            process.wait(GRACE)
        except subprocess.TimeoutExpired:
            continue
