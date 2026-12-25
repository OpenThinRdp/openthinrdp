"""The person at the device, as the session needs them: to say what is going on, and to ask. The screens do it
(kiosk/screens)."""

import asyncio
from collections.abc import Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ..texts import Texts


@dataclass(frozen=True)
class Button:
    name: str  # what ask() returns
    text: str
    main: bool = False  # the coloured one, that Enter presses


def ok(say: Texts) -> list[Button]:
    """The only button of a screen that just says something."""
    return [Button("ok", say.show("OK"), main=True)]


@dataclass(frozen=True)
class Message:
    """A screen that says something, or asks."""

    icon: str
    heading: str
    text: str
    small: str = ""  # a line under all of it
    picture: Path | None = None
    beside: str = ""  # the words of the picture
    left: str | None = None  # of several buttons, the one a screen left alone answers; None = it stays


class Busy(Protocol):
    cancelled: asyncio.Event  # the button of the screen

    def say(self, text: str, part: int | None = None) -> None:
        """PART: how much is done, 0-100."""


class Person(Protocol):
    def busy(self, heading: str, text: str, cancel: str = "") -> AbstractContextManager[Busy]:
        """A screen for work that goes on; CANCEL is the text of its button."""

    async def ask(self, message: Message, buttons: Sequence[Button] = (), seconds: float = 0) -> str:
        """The name of the button pressed; "" = the seconds are over."""

    def toast(self, text: str, seconds: float) -> None:
        """A word in the corner, above everything, that asks nothing."""
