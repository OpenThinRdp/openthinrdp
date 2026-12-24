"""The screens: which one is the main one and their order from left to right. Each shows its number while this is
open."""

from typing import TYPE_CHECKING

from gi.repository import Gtk

from ... import events
from ...session.person import Button, Message, ok
from ..monitors import row as ordered
from .display import Page
from .fields import chooser, screens
from .icons import icon
from .style import dp
from .widgets import actions, button, label, row, styled

if TYPE_CHECKING:
    from ..state import Kiosk


def _number(kiosk: "Kiosk", number: int, at: tuple[int, int], width: int) -> Gtk.Window:
    window = styled(Gtk.Window(type=Gtk.WindowType.POPUP), "screennum")
    window.add(styled(Gtk.Label(label=str(number)), "screennum"))
    side = max(dp(120), width // 6)
    window.set_default_size(side, side)
    window.move(at[0] + dp(30), at[1] + dp(30))
    window.show_all()
    return window


class Order:
    """The screens from left to right; a button between two neighbours swaps them."""

    def __init__(self, numbers: list[str], value: str) -> None:
        self.numbers, self.value = list(numbers), value  # the value of the setting: "" = automatic
        self.box = row(gap=8)
        self._draw()

    def _draw(self) -> None:
        for child in self.box.get_children():
            child.destroy()
        for at, number in enumerate(self.numbers):
            if at:
                self.box.add(button("⇄", "secondary", lambda at=at: self.swap(at)))
            self.box.add(styled(Gtk.Label(label=f"  {number}  "), "heading"))
        self.box.show_all()

    def swap(self, at: int) -> None:
        self.numbers[at - 1 : at + 1] = self.numbers[at - 1 : at + 1][::-1]
        self.value = ",".join(self.numbers)
        self._draw()

    def reset(self) -> None:
        self.numbers, self.value = sorted(self.numbers), ""
        self._draw()


async def _chosen(kiosk: "Kiosk", page: Page, order: Order, primary: str) -> dict[str, str] | None:
    """The card of the screens, until answered."""
    say = kiosk.say
    main = chooser(screens(kiosk, "DISPLAY_PRIMARY"), primary or "auto")
    automatic = button(say.show("AUTOMATIC"), "secondary", order.reset)
    buttons = [Button("close", say.show("CANCEL")), Button("save", say.show("SAVE"), main=True)]
    for widget in (
        icon("screens", size=40),
        label(say.show("SCREENS"), "heading"),
        label(say.show("SCREENS_TEXT"), "text"),
        label(say.show("Label_DISPLAY_PRIMARY"), "field", left=True),
        main,
        label(say.show("Label_DISPLAY_ORDER"), "field", left=True),
        row(order.box, automatic, gap=14),
        actions(page, buttons, halign=Gtk.Align.END),
    ):
        page.card.add(widget)
    page.escape("close")
    page.body.show_all()
    if await page.wait() == "close":
        return None
    return {"DISPLAY_PRIMARY": main.get_active_id() or "auto", "DISPLAY_ORDER": order.value}


async def _asked(kiosk: "Kiosk", before: dict[str, str]) -> dict[str, str] | None:
    """The screen, over the numbers on the monitors: what was chosen, None = cancelled."""
    names = [m.name for m in kiosk.connected]
    line = [str(names.index(m.name) + 1) for m in ordered(kiosk.connected, before["DISPLAY_ORDER"]) if m.place]
    shown = [_number(kiosk, n, m.place, m.width) for n, m in enumerate(kiosk.connected, 1) if m.place]
    try:
        with Page(kiosk.display, 460) as page:
            order = Order(line, before["DISPLAY_ORDER"])
            return await _chosen(kiosk, page, order, before["DISPLAY_PRIMARY"])
    finally:
        for window in shown:
            window.destroy()


async def open(kiosk: "Kiosk") -> None:
    """Saved without the PIN while SCREENS_BUTTON is on, and laid out at once."""
    say, settings = kiosk.say, kiosk.settings
    before = {key: settings.get(key) for key in ("DISPLAY_PRIMARY", "DISPLAY_ORDER")}
    chosen = await _asked(kiosk, before)
    if chosen is None or chosen == before:
        return
    answer = await kiosk.save(**chosen)
    if not answer.code:
        events.event(
            f"screens chosen on the sign-in screen: main {chosen['DISPLAY_PRIMARY']}, order {chosen['DISPLAY_ORDER']}"
        )
        return
    await kiosk.screens.ask(Message("error", say.show("INVALID"), "\n".join(answer.lines)), ok(say))
