"""A FreeRDP that says what a test wants, an otrd and a person that write down what they are asked, a clock that runs 50
times faster."""

import asyncio
import json
import os
import shutil
import tempfile
import time
import unittest
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Self
from unittest import mock

from otr import client, conf, connect, device, hardware, paths, redirect, x11
from otr.freerdp import Desk
from otr.session import hang
from otr.session.person import Button, Message
from otr.signin import people

SPEED = 50
# A bash that reads its arguments as FreeRDP does, then runs the script of its turn (the last one for the turns after)
FREERDP = """#!/bin/bash
fd=${1##*:}
n=$(($(cat $FAKE/runs 2>/dev/null || echo 0) + 1)); echo $n > $FAKE/runs
cat <&$fd > $FAKE/args.$n
e(){ echo "$1" >&$FREERDP_EVENT_FD; }
while [ ! -f $FAKE/turn.$n ]; do n=$((n - 1)); done
. $FAKE/turn.$n
"""


def event(kind: str, **more: object) -> str:
    return f"e '{json.dumps({'event': kind, **more})}'\n"


def wait(seconds: float) -> str:
    return f"sleep {seconds / SPEED}\n"


BROKER, MACHINE = "broker.example.test", "vm1.example.test"


def answered(server: str) -> str:
    """As xfreerdp says it with every security, NLA too (tests/freerdp)."""
    return event("answered", server=server, port=3389, address="192.0.2.1")


CONNECTING = event("connecting", server=BROKER, port=3389)
MOVED = event("connecting", server=MACHINE, port=3389)
ANSWERED = answered(BROKER)
WINDOW = CONNECTING + ANSWERED + MOVED + answered(MACHINE) + event("window")
DESKTOP = WINDOW + event("channel", name="TextInput_ServerToClientDVC", accepted=True)


def alive(*, udp: bool = False, received: int = 1000) -> str:
    return event("alive", udp=udp, received=received, sent=0, rtt=10, bandwidth=0)


def ended(code: int, error: str = "", info: int = 0, **more: object) -> str:
    return event("ended", code=code, error=error, info=info, info_name="", **more) + f"exit {code}\n"


def patch_all(test: unittest.TestCase, replaced: Iterable[tuple[object, str, object]]) -> None:
    """Each (owner, name, value) replaced until the test ends."""
    for owner, name, value in replaced:
        patcher = mock.patch.object(owner, name, value)
        patcher.start()
        test.addCleanup(patcher.stop)


def read_only_from(test: unittest.TestCase, *files: Path) -> None:
    """The layers of the settings made from now on read these files, not those of the computer."""
    patch_all(test, [(conf.Layers.__init__, "__defaults__", (files,))])


def layers(**values: str) -> conf.Layers:
    """These settings alone, no file read."""
    made = conf.Layers(())
    made.layers = [values]
    return made


class Clock(asyncio.SelectorEventLoop):
    def __init__(self) -> None:
        super().__init__()
        self.started = time.monotonic()
        select = self._selector.select  # type: ignore[attr-defined]

        def faster(limit=None):
            return select(None if limit is None else limit / SPEED)

        self._selector.select = faster  # type: ignore[attr-defined]

    def time(self) -> float:
        return self.started + (time.monotonic() - self.started) * SPEED


class Texts:
    """A text is its key and its values."""

    def show(self, key: str, *values: str) -> str:
        return " ".join((key, *values))


class Busy:
    def __init__(self) -> None:
        self.cancelled = asyncio.Event()
        self.said: list[str] = []

    def say(self, text: str, part: int | None = None) -> None:
        self.said.append(text)


class Person:
    """Answers are the names of the buttons, in turn; CANCEL_ON: the screen whose button is pressed, 1 s after it
    shows."""

    def __init__(self, answers: Sequence[str] = (), cancel_on: str = "") -> None:
        self.answers, self.cancel_on = list(answers), cancel_on
        self.asked: list[tuple[str, str]] = []
        self.screens: list[tuple[str, Busy]] = []
        self.toasts: list[str] = []

    @contextmanager
    def busy(self, heading: str, text: str, cancel: str = "") -> Iterator[Busy]:
        screen = Busy()
        self.screens.append((heading, screen))
        if self.cancel_on and heading.startswith(self.cancel_on):
            asyncio.get_running_loop().call_later(1, screen.cancelled.set)
        yield screen

    async def ask(self, message: Message, buttons: Sequence[Button] = (), seconds: float = 0) -> str:
        self.asked.append((message.heading, message.text))
        return self.answers.pop(0) if self.answers else ""

    def toast(self, text: str, seconds: float) -> None:
        self.toasts.append(text)


class Uevents:
    changed: asyncio.Queue[None]

    def __init__(self, subsystem: str) -> None:
        pass

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        pass

    async def next(self) -> dict[str, str]:
        await Uevents.changed.get()
        return {}


class Device(unittest.TestCase):
    """A device in a folder of its own: its settings, its events, nothing of the computer the test runs on."""

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.idle = 0.0
        self.badges: asyncio.Queue[str] = asyncio.Queue()
        for name in ("run", "bin", "sys", "dev", "etc"):
            (self.folder / name).mkdir()
        self.run_folder = self.folder / "run"
        program = self.folder / "bin/xfreerdp3"
        program.write_text(FREERDP)
        program.chmod(0o755)
        self.asked: list[tuple[str, dict[str, object]]] = []
        self.settings(DOMAIN="example.test", BROKER="broker.example.test", RDP_AUTH="ntlm")
        found = (self.folder / "conf", self.folder / "site", paths.HOME / "defaults.conf")
        read_only_from(self, *found)
        for owner, name, value in (
            (paths, "EVENTS", self.folder / "events"),
            (paths, "STATE", self.folder),
            (paths, "ETC", self.folder / "etc"),
            (hardware, "SYS", self.folder / "sys"),
            (redirect, "DEV", self.folder / "dev"),
            (redirect, "TOUCH_SEEN", self.folder / "touch-usb"),
            (people, "PEOPLE", self.folder / "etc/signin/p"),
            (x11, "idle", lambda: self.idle),
            (hang, "REPORT", self.folder / "session-hang.log"),
            (client, "ask", self.otrd),
            (device, "freerdp", lambda: "3.35.0~udp"),  # ours
        ):
            self.patch(owner, name, value)
        for owner, name, result in (
            (connect, "lacking", ""),
            (connect, "own_ip", "192.0.2.9"),
            (connect, "addresses", ["192.0.2.1"]),
            (connect, "learnable_mac", ""),
            (redirect, "sound", "speaker none, microphone none"),
        ):
            self.patch(owner, name, mock.AsyncMock(return_value=result))
        environment = {
            "PATH": f"{self.folder}/bin:{os.environ['PATH']}",
            "HOME": str(self.folder),
            "FAKE": str(self.folder),
        }
        self.patch(os, "environ", {**os.environ, **environment})

    def patch(self, owner: object, name: str, value: Any) -> None:
        patcher = mock.patch.object(owner, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def otrd(self, operation: str, **fields: object) -> client.Answer:
        self.asked.append((operation, fields))
        return client.Answer()

    def settings(self, **values: str) -> None:
        (self.folder / "conf").write_text("".join(f"{k}={v}\n" for k, v in values.items()))

    def turns(self, *scripts: str) -> None:
        for number, script in enumerate(scripts, 1):
            (self.folder / f"turn.{number}").write_text(script)

    def events(self) -> str:
        return (self.folder / "events").read_text() if (self.folder / "events").is_file() else ""

    def arguments_of(self, turn: int) -> list[str]:
        return (self.folder / f"args.{turn}").read_text().splitlines()

    def runs(self) -> int:
        return int((self.folder / "runs").read_text()) if (self.folder / "runs").is_file() else 0

    def desk(self, **more: Any) -> Desk:
        return Desk(Texts(), self.run_folder, badges=self.badges, **more)  # type: ignore[arg-type]
