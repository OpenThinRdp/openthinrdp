"""Monospaced text with buttons: the diagnostics, the test of the hardware and its report for the project."""

import re
import urllib.parse
from collections.abc import Sequence
from typing import TYPE_CHECKING

from gi.repository import Gtk

from ... import client, events, files, paths
from ...session.person import Button, Message
from ...hardware import model
from .. import browser, diagnostics
from .display import Page
from .widgets import actions, label, printable, scrolled, styled

if TYPE_CHECKING:
    from ..state import Kiosk

PROJECT = "https://github.com/OpenThinRdp/openthinrdp"
LONGEST = 2000  # bytes of the report in the address: GitHub may refuse a longer one, and the report would arrive empty


async def show(kiosk: "Kiosk", heading: str, intro: str, body: str, more: Sequence[Button] = ()) -> str:
    """The name of the button pressed, "close" at the end."""
    say = kiosk.say
    with Page(kiosk.display, 900, 600) as page:
        view = styled(
            Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=4), "mono"
        )
        view.get_buffer().set_text(printable(body))
        close = Button("close", say.show("CLOSE"), main=not any(b.main for b in more))
        page.show(
            label(heading, "heading", left=True),
            label(intro, "small", chars=120, left=True),
            scrolled(view),
            actions(page, [*more, close], halign=Gtk.Align.END),
            escape="close",
        )
        return await page.wait()


def issue(report: str, title: str) -> str:
    """The address that opens the report on GitHub, filled in: the person sends it with their own account."""
    report, title = printable(report), printable(title)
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


async def check_hardware(kiosk: "Kiosk") -> None:
    say = kiosk.say
    with kiosk.screens.busy(say.show("TEST"), say.show("TEST_RUN")):
        tested = await client.request("hardware.test")
    if tested.code:  # the report there is would be the one of before
        await _say(kiosk, "error", "TEST", "TEST_FAIL")
        return
    report = files.read(paths.SELFTEST)
    # this page asks no PIN: a browser with an address bar only where the settings already give one
    send = [Button("send", say.show("TEST_SEND"))] if kiosk.settings.get("WEB_BUTTON") == "browser" else []
    if not report or await show(kiosk, say.show("TEST"), say.show("TEST_TEXT"), report, send) != "send":
        return
    pc = model()
    # the browser of the web button: the person writes in it, and closes it
    address = issue(report, f"Hardware report: {pc.vendor} {pc.product}")
    await browser.show(kiosk, address, kiosk.settings.get("WEB_BUTTON"))


async def _say(kiosk: "Kiosk", icon: str, heading: str, words: str) -> None:
    """A message with a Close button."""
    say = kiosk.say
    close = [Button("ok", say.show("CLOSE"), main=True)]
    await kiosk.screens.ask(Message(icon, say.show(heading), say.show(words)), close)


async def show_diagnostics(kiosk: "Kiosk") -> None:
    """Nothing can be changed here: no PIN."""
    say = kiosk.say
    more = [Button("test", say.show("TEST")), Button("send", say.show("DIAG_SEND"))]
    with kiosk.screens.busy(say.show("DIAG"), say.show("DIAG_COLLECT")):
        report = await diagnostics.report(kiosk)
    match await show(kiosk, say.show("DIAG"), say.show("DIAG_TEXT"), report, more):
        case "test":
            await check_hardware(kiosk)
        case "send":
            # the whole diagnostics for the administrator: into the management folder, else kept on the device
            with kiosk.screens.busy(say.show("DIAG"), say.show("DIAG_COLLECT")):
                collected = await client.request("diagnostics.collect", why="device")
            if collected.code:
                await _say(kiosk, "error", "DIAG", "DIAG_NOTSENT")
            else:
                await _say(kiosk, "info", "DIAG", "DIAG_SENT" if kiosk.settings.get("MGMT_SHARE") else "DIAG_LOCAL")
