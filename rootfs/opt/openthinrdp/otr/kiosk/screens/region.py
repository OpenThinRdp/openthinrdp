"""The language and the keyboard at the first start, as Windows asks them: the page in the language chosen at once."""
import asyncio
from typing import TYPE_CHECKING

from gi.repository import Gtk

from ... import texts
from ...session.person import Button
from .. import keyboard
from .display import Page
from .fields import chooser
from .icons import icon
from .style import dp
from .widgets import actions, label

if TYPE_CHECKING:
    from ..state import Kiosk


async def choose(kiosk: "Kiosk") -> tuple[str, str]:
    """(language, keyboard). The keyboard follows the language until one is chosen by hand; it is set at once, to be tried."""
    language = kiosk.settings.get("LANGUAGE") or "en"
    with Page(kiosk.display, 520) as page:
        heading, intro = label("", "heading"), label("", "text")
        titles = [label("", "field", left=True) for _ in range(2)]
        languages = chooser({code: texts.name_of(code) for code in texts.languages()}, language)
        keyboards = chooser(keyboard.NAMES, keyboard.wanted(kiosk.settings))
        trying, buttons = Gtk.Entry(), actions(page, [Button("next", "", main=True)], halign=Gtk.Align.END)
        following = keyboard.wanted(kiosk.settings) == keyboard.of_language(language)

        def chosen_by_hand(_: Gtk.ComboBoxText) -> None:
            nonlocal following
            following = False

        def keyboard_changed(_: Gtk.ComboBoxText) -> None:
            kiosk.beside(keyboard.use(keyboards.get_active_id()))

        def translate(_: Gtk.ComboBoxText | None = None) -> None:
            code = languages.get_active_id()
            say = texts.Texts(code)
            for made, key in zip((heading, intro, *titles), ("REGION_T", "REGION", "F_LANGUAGE", "F_KEYBOARD")):
                made.set_text(say.show(key))
            trying.set_placeholder_text(say.show("REGION_TRY"))
            buttons.get_children()[0].set_label(say.show("NEXT"))
            if following:
                keyboards.handler_block(by_hand)
                keyboards.set_active_id(keyboard.of_language(code))
                keyboards.handler_unblock(by_hand)

        by_hand = keyboards.connect("changed", chosen_by_hand)
        keyboards.connect("changed", keyboard_changed)
        languages.connect("changed", translate)
        grid = Gtk.Grid(column_spacing=dp(16), row_spacing=dp(10), margin_top=dp(10))
        for at, (title, widget) in enumerate(zip((*titles, None), (languages, keyboards, trying))):
            if title:
                grid.attach(title, 0, at, 1, 1)
            grid.attach(widget, 1, at, 1, 1)
        for widget in (icon("globe", size=46), heading, intro, grid, buttons):
            page.card.add(widget)
        translate()
        languages.connect("map", lambda w: w.grab_focus())
        page.body.show_all()
        await page.wait()
        await asyncio.sleep(0)          # the last change of the keyboard is under way
        return languages.get_active_id(), keyboards.get_active_id()
