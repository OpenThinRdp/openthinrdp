"""Monospaced text with buttons: the diagnostics, the test of the hardware and its report for the project."""

import re
import urllib.parse
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from gi.repository import Gtk

from ... import client, events, files, paths
from ...session.person import Button, Message
from .. import browser, diagnostics as device
from .display import Page
from .widgets import actions, label, scrolled

if TYPE_CHECKING:
    from ..state import Kiosk

TESTED = paths.RUN / "openthinrdp-selftest.md"
PROJECT = "https://github.com/OpenThinRdp/openthinrdp"
LONGEST = 2000  # bytes of the report in the address: GitHub may refuse a longer one, and the report would arrive empty


async def show(kiosk: "Kiosk", heading: str, intro: str, body: str, more: Sequence[Button] = ()) -> str:
    """The name of the button pressed, "close" at the end."""
    say = kiosk.say
    with Page(kiosk.display, 900, 600) as page:
        view = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=4)
        view.get_style_context().add_class("mono")
        view.get_buffer().set_text(body)
        close = Button("close", say.show("CLOSE"), main=not any(b.main for b in more))
        for widget in (
            label(heading, "heading", left=True),
            label(intro, "small", chars=120, left=True),
            scrolled(view),
            actions(page, [*more, close], halign=Gtk.Align.END),
        ):
            page.card.add(widget)
        page.escape("close")
        page.body.show_all()
        return await page.wait()


def issue(report: str, title: str) -> str:
    """The address that opens the report on GitHub, filled in: the person sends it with their own account."""
    if len(report.encode()) > LONGEST:  # the problems first (they stand at the end), cut at the end of a line, and said
        lines = report.split("\n")
        problems = [line for line in lines[1:] if line.startswith(("- `FAIL`", "- `WARN`"))]
        kept = "\n".join([lines[0], *problems, *(line for line in lines[1:] if line not in problems)])
        report = (
            kept.encode()[:LONGEST].decode("utf-8", "ignore").rsplit("\n", 1)[0]
            + "\n\n(report cut here: the first part only)\n"
        )
    # something to fix: an issue; all well: a post in Show and tell, so the issues keep the faults
    broken = re.search(r"^- `FAIL`|^- `WARN` \*\*Missing firmware\*\*", report, re.MULTILINE)
    where = "issues/new?labels=hardware-report&" if broken else "discussions/new?category=show-and-tell&"
    events.event(f"hardware report opened on GitHub to be sent ({'issue' if broken else 'discussion'})")
    return f"{PROJECT}/{where}title={urllib.parse.quote(title.strip())}&body={urllib.parse.quote(report)}"


async def hardware(kiosk: "Kiosk") -> None:
    say = kiosk.say
    with kiosk.screens.busy(say.show("TEST"), say.show("TEST_RUN")):
        await client.request("hardware.test")
    report = files.read(TESTED)
    send = [Button("send", say.show("TEST_SEND"))]
    if not report or await show(kiosk, say.show("TEST"), say.show("TEST_TEXT"), report, send) != "send":
        return
    maker, model = (files.value(Path("/sys/class/dmi/id") / name) for name in ("sys_vendor", "product_name"))
    await browser.show(kiosk, issue(report, f"Hardware report: {maker} {model}"), "kiosk")


async def diagnostics(kiosk: "Kiosk") -> None:
    """Nothing can be changed here: no PIN."""
    say = kiosk.say
    more = [Button("test", say.show("TEST")), Button("send", say.show("DIAG_SEND"))]
    match await show(kiosk, say.show("DIAG"), say.show("DIAG_TEXT"), await device.report(kiosk), more):
        case "test":
            await hardware(kiosk)
        case "send":
            # the whole diagnostics for the administrator: into the management folder, else kept on the device
            with kiosk.screens.busy(say.show("DIAG"), say.show("DIAG_COLLECT")):
                await client.request("diagnostics.collect", why="device")
            words = say.show("DIAG_SENT" if kiosk.settings.get("MGMT_SHARE") else "DIAG_LOCAL")
            await kiosk.screens.ask(
                Message("info", say.show("DIAG"), words), [Button("ok", say.show("CLOSE"), main=True)]
            )
