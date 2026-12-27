"""The PIN of the settings: anyone at the device could change where it connects."""

from typing import TYPE_CHECKING, cast

from gi.repository import Gtk

from ... import client
from ...session.person import Button, Message
from ...settings import pin
from .display import Page
from .icons import icon
from .widgets import actions, label

if TYPE_CHECKING:
    from ..state import Kiosk


async def ask(kiosk: "Kiosk") -> str | None:
    """The PIN typed and right, "" when none is set; None = not given."""
    if not pin.is_set(kiosk.settings):
        return ""
    say = kiosk.say
    with Page(kiosk.display, 400) as page:
        entry = Gtk.Entry(visibility=False, input_purpose=Gtk.InputPurpose.PIN)
        entry.connect("activate", lambda _: page.answer("ok"))
        entry.connect("map", lambda _: entry.grab_focus())
        buttons = [Button("cancel", say.show("CANCEL")), Button("ok", say.show("OK"), main=True)]
        page.show(
            icon("gear", size=40),
            label(say.show("PIN_ASK"), "heading"),
            entry,
            actions(page, buttons, halign=Gtk.Align.END),
            escape="cancel",
        )
        while True:
            if await page.wait() == "cancel":
                return None
            if typed := entry.get_text():
                break
    answer = await client.request("pin.check", pin=typed)
    if answer.text == "ok":
        return cast("str", typed)  # the programs that save check it again
    if answer.code:
        words = say.show("PIN_UNCHECKED")
    else:
        words = say.show("BAD_PIN_LOCKED" if answer.text == "locked" else "PIN_WRONG")
    await kiosk.screens.ask(Message("error", words, ""), seconds=3)
    return None
