"""Headsets, keyboards, mice: the devices around, one paired or removed (bt.sh as root, through otrd)."""

from typing import TYPE_CHECKING

from ... import client
from ...session.person import Button
from .display import Page
from .lists import listbox, refill
from .widgets import actions, label, restyle, row, scrolled

if TYPE_CHECKING:
    from ..state import Kiosk


async def page(kiosk: "Kiosk", typed: str) -> None:
    say = kiosk.say
    with Page(kiosk.display, 640, 560) as shown:
        listed, result = listbox(), label("", "text", chars=80, left=True)
        buttons = row(actions(shown, [Button("scan", say.show("WP_REFRESH"))]), gap=10)
        changes = [
            Button("remove", say.show("BT_REMOVE")),
            Button("close", say.show("CLOSE")),
            Button("pair", say.show("BT_PAIR"), main=True),
        ]
        buttons.pack_end(actions(shown, changes), False, False, 0)
        for widget in (
            label(say.show("BT_HEADING"), "heading", left=True),
            label(say.show("BT_HINT"), "text", chars=80, left=True),
            scrolled(listed),
            result,
            buttons,
        ):
            shown.card.add(widget)
        shown.escape("close")
        shown.body.show_all()

        async def scan() -> None:
            restyle(result, say.show("BT_SCANNING"), "result-busy")
            found = await client.request("bluetooth.scan")
            rows = []
            for fields in (line.split("\t") for line in found.lines):
                if len(fields) > 2:  # the address first, the paired flag last, the name between
                    paired = "   · " + say.show("BT_PAIRED") if fields[-1] == "1" else ""
                    rows.append(
                        (
                            fields[0],
                            label(f"{' '.join(fields[1:-1])}  ({fields[0]}){paired}", "text", chars=70, left=True),
                        )
                    )
            refill(listed, rows)
            why = found.text or say.show("BT_FAIL") if found.code else "" if rows else say.show("BT_NONEFOUND")
            restyle(result, why, "result-err" if found.code else "text")

        what = "scan"
        while what != "close":
            shown.card.set_sensitive(False)
            chosen = listed.get_selected_row()
            if what == "scan":
                await scan()
            elif chosen:
                restyle(result, say.show("BT_SCANNING") if what == "pair" else "", "result-busy")
                answer = await client.request(f"bluetooth.{what}", mac=chosen.get_name(), pin=typed)
                if answer.code:
                    restyle(result, answer.lines[0] if answer.lines else say.show("BT_FAIL"), "result-err")
                else:
                    await scan()
                    restyle(result, say.show("BT_OK"), "result-ok")
            shown.card.set_sensitive(True)
            what = await shown.wait()
