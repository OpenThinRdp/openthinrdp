"""Headsets, keyboards, mice: the devices around, one paired or removed (bt.sh as root, through otrd)."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from gi.repository import Gtk

from ... import client, texts
from ...session.person import Button
from .display import Page
from .lists import refill
from .widgets import actions, label, restyle, row, scrolled

if TYPE_CHECKING:
    from ..state import Kiosk


@dataclass(frozen=True)
class _Devices:
    """The list of the screen and the line under it."""

    listed: Gtk.ListBox
    result: Gtk.Label
    say: texts.Texts

    async def scan(self) -> None:
        restyle(self.result, self.say.show("BT_SCANNING"), "result-busy")
        found = await client.request("bluetooth.scan")
        rows = []
        for fields in (line.split("\t") for line in found.lines):
            if len(fields) > 2:  # the address first, the paired flag last, the name between
                paired = "   · " + self.say.show("BT_PAIRED") if fields[-1] == "1" else ""
                name = f"{' '.join(fields[1:-1])}  ({fields[0]}){paired}"
                rows.append((fields[0], label(name, "text", chars=70, left=True)))
        refill(self.listed, rows)
        if found.code:
            why = found.text or self.say.show("BT_FAIL")
        else:
            why = "" if rows else self.say.show("BT_NONEFOUND")
        restyle(self.result, why, "result-err" if found.code else "text")

    async def act(self, what: str, mac: str, typed: str) -> None:
        """ "pair" or "remove" asked to otrd, then the list as it is."""
        restyle(self.result, self.say.show("BT_PAIRING") if what == "pair" else "", "result-busy")
        answer = await client.request(f"bluetooth.{what}", mac=mac, pin=typed)
        if answer.code:
            restyle(self.result, answer.lines[0] if answer.lines else self.say.show("BT_FAIL"), "result-err")
            return
        await self.scan()
        restyle(self.result, self.say.show("BT_OK"), "result-ok")


def _laid_out(page: Page, devices: _Devices) -> None:
    say = devices.say
    buttons = row(actions(page, [Button("scan", say.show("WP_REFRESH"))]), gap=10)
    changes = [
        Button("remove", say.show("BT_REMOVE")),
        Button("close", say.show("CLOSE")),
        Button("pair", say.show("BT_PAIR"), main=True),
    ]
    acting = actions(page, changes)
    buttons.pack_end(acting, False, False, 0)
    # to pair or remove there must be a device chosen: till then the two cannot be pressed
    needing = [made for made, what in zip(acting.get_children(), changes, strict=True) if what.name != "close"]

    def chosen(listed: Gtk.ListBox) -> None:
        for made in needing:
            made.set_sensitive(listed.get_selected_row() is not None)

    devices.listed.connect("selected-rows-changed", chosen)
    chosen(devices.listed)
    page.show(
        label(say.show("BT_HEADING"), "heading", left=True),
        label(say.show("BT_HINT"), "text", chars=80, left=True),
        scrolled(devices.listed),
        devices.result,
        buttons,
        escape="close",
    )


async def page(kiosk: "Kiosk", typed: str) -> None:
    say = kiosk.say
    with Page(kiosk.display, 640, 560) as shown:
        devices = _Devices(Gtk.ListBox(), label("", "text", chars=80, left=True), say)
        _laid_out(shown, devices)
        what = "scan"
        while what != "close":
            shown.card.set_sensitive(False)
            chosen = devices.listed.get_selected_row()
            if what == "scan":
                await devices.scan()
            elif chosen:
                await devices.act(what, chosen.get_name(), typed)
            shown.card.set_sensitive(True)
            what = await shown.wait()
