"""Around the sign-in card: clock, network, settings, the name of the device, power."""

import asyncio
import enum
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from gi.repository import Gtk

from ... import texts
from ...conf import Layers
from ...session.person import Button
from ...texts import Texts
from ..network import Link
from .display import Page
from .icons import Icon, icon, network
from .style import WHITE, dp
from .widgets import button, column, every, label, row, styled

START, END = Gtk.Align.START, Gtk.Align.END


class Choice(enum.Enum):
    """What was pressed instead of signing in."""

    SETTINGS = enum.auto()
    NETWORK = enum.auto()
    DIAGNOSTICS = enum.auto()
    MONITORS = enum.auto()
    WEB = enum.auto()
    OTHER_WAY = enum.auto()
    RESTART = enum.auto()
    POWER_OFF = enum.auto()


@dataclass(frozen=True)
class Band:
    """Something to know, at the top: it takes nothing from who is signing in."""

    heading: str
    text: str
    buttons: Sequence[Button]
    pressed: Callable[[str], object]  # with the name of the button; the band is gone then


@dataclass(frozen=True)
class Around:
    device: str
    link: Callable[[], Link]  # the network now; it may take a moment
    settings: Layers
    monitors: bool = False  # more than one: which is the main one, and their order
    web: str = ""  # the text of the button of the web page
    band: Band | None = None


def corner(name: str, page: Page, tip: str, pressed: Callable[[], object]) -> Gtk.Button:
    made = button("", "corner", pressed, focus=False)
    made.remove(made.get_child())
    made.add(icon(name, page.display.look.ink))
    made.set_tooltip_text(tip)
    return made


def clock(settings: Layers, say: Texts) -> Gtk.Box:
    hour, date = styled(Gtk.Label(xalign=0), "clock"), styled(Gtk.Label(xalign=0), "date")

    def tick() -> None:
        now = time.localtime()
        hour.set_text(texts.hour(settings))
        date.set_text(
            say.show(
                "DATE",
                say.show("DAYS").split("|")[now.tm_wday],
                str(now.tm_mday),
                say.show("MONTHS").split("|")[now.tm_mon - 1],
            )
        )

    every(5000, hour, tick)
    return column(hour, date, halign=START, valign=START, margin=dp(26))


def network_button(page: Page, around: Around, say: Texts, device: Gtk.Label) -> Gtk.Button:
    """Kept current: cable, Wi-Fi with its name and strength, or red without a network or an address."""
    drawing, text = Icon(20), Gtk.Label()
    made = button("", "netpill", lambda: page.answer(Choice.NETWORK), focus=False)
    made.remove(made.get_child())
    made.add(row(drawing, text, gap=8))

    async def look() -> None:
        while True:
            link = await asyncio.to_thread(around.link)
            said = {
                "wired": say.show("NET_CABLE"),
                "wifi": " · ".join(filter(None, (say.show("F_WIFI"), link.name))),
            }.get(link.kind, say.show("NET_NONE"))
            down = not link.address
            text.set_text(f"{said} · {say.show('NET_NOIP')}" if down and link.kind != "none" else said)
            made.set_tooltip_text(link.address or said)
            device.set_text("  ·  ".join(filter(None, (around.device, link.address))))
            context = made.get_style_context()
            (context.add_class if down else context.remove_class)("down")
            drawing.change(*network(link.kind, link.bars, WHITE if down else page.display.look.ink))
            await asyncio.sleep(5)

    looking = asyncio.create_task(look())
    made.connect("destroy", lambda _: looking.cancel())
    return made


def band(what: Band) -> Gtk.Box:
    def press(name: str) -> None:
        made.destroy()
        what.pressed(name)

    buttons = row(
        *(
            button(b.text, "primary" if b.main else "secondary", lambda b=b: press(b.name), focus=False)
            for b in what.buttons
        ),
        gap=10,
        halign=END,
    )
    made = styled(
        column(
            row(icon("warn", size=28), label(what.heading, "heading", chars=44, left=True), gap=12),
            label(what.text, "text", left=True),
            buttons,
            gap=10,
            halign=Gtk.Align.CENTER,
            valign=START,
            margin=dp(24),
        ),
        "toast",
    )
    return made


def power(page: Page, say: Texts) -> Gtk.Box:
    menu = column(
        *(
            button(say.show(text), "menu", lambda choice=choice: page.answer(choice))
            for text, choice in (("RESTART", Choice.RESTART), ("SHUTDOWN", Choice.POWER_OFF))
        ),
        margin=dp(6),
    )
    menu.show_all()
    popover = Gtk.Popover(position=Gtk.PositionType.TOP)
    popover.add(menu)
    made = corner("power", page, say.show("POWER"), popover.popup)
    popover.set_relative_to(made)
    return row(made, halign=END, valign=END, margin=dp(22))


def around(page: Page, what: Around, say: Texts) -> None:
    device = styled(Gtk.Label(label=what.device, xalign=0), "device")
    top = row(network_button(page, what, say, device), gap=10, halign=END, valign=START, margin=dp(22))
    if what.monitors:
        top.add(corner("screens", page, say.show("SCREENS"), lambda: page.answer(Choice.MONITORS)))
    top.add(corner("info", page, say.show("DIAG"), lambda: page.answer(Choice.DIAGNOSTICS)))
    top.add(corner("gear", page, say.show("SETTINGS"), lambda: page.answer(Choice.SETTINGS)))
    left = column(gap=8, halign=START, valign=END, margin=dp(24))
    if what.web:
        web = button(what.web, "webbtn", lambda: page.answer(Choice.WEB), focus=False)
        web.set_halign(START)
        left.add(web)
    left.add(device)
    for part in (clock(what.settings, say), top, left, power(page, say)):
        page.body.add_overlay(part)
    if what.band:
        page.body.add_overlay(band(what.band))
