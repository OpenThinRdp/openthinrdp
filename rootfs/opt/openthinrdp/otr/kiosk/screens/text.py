"""Monospaced text with buttons: the diagnostics, the test of the hardware and its report for the project."""

from collections.abc import Sequence
from typing import TYPE_CHECKING, cast

from gi.repository import Gtk

from ... import client, files, paths
from ...session.person import Button, Message
from .. import diagnostics
from .display import Page
from .widgets import actions, label, printable, scrolled, styled

if TYPE_CHECKING:
    from ..state import Kiosk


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
        return cast("str", await page.wait())


async def check_hardware(kiosk: "Kiosk") -> None:
    say = kiosk.say
    with kiosk.screens.busy(say.show("TEST"), say.show("TEST_RUN")):
        tested = await client.request("hardware.test")
    # after a test that failed, the report there is would be the one of before
    if tested.code or not (report := files.read(paths.SELFTEST)):
        await _say(kiosk, "error", "TEST", "TEST_FAIL")
        return
    send = Button("send", say.show("TEST_SEND"), main=True)
    if await show(kiosk, say.show("TEST"), say.show("TEST_TEXT"), report, [send]) != "send":
        return
    with kiosk.screens.busy(say.show("TEST"), say.show("TEST_SENDING")):
        sent = await client.request("hardware.send")
    if sent.code:
        await _say(kiosk, "error", "TEST", "TEST_NOTSENT")
    else:
        await _say(kiosk, "info", "TEST", "TEST_SENT")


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
