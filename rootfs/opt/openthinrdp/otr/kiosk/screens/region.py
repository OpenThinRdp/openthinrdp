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
from .widgets import actions, label, titled

if TYPE_CHECKING:
    from ..state import Kiosk


class Region:
    """The screen of language and keyboard: what it says follows the language chosen."""

    def __init__(self, kiosk: "Kiosk", page: Page) -> None:
        self.kiosk, self.page = kiosk, page
        self.trials: list[asyncio.Future[bool]] = []  # the keyboards being set, to be tried
        language = kiosk.settings.get("LANGUAGE") or "en"
        self.heading, self.intro = label("", "heading"), label("", "text")
        self.titles = [label("", "field", left=True) for _ in range(2)]
        self.languages = chooser({code: texts.name_of(code) for code in texts.languages()}, language)
        self.keyboards = chooser(keyboard.NAMES, keyboard.wanted(kiosk.settings))
        self.trying, self.buttons = Gtk.Entry(), actions(page, [Button("next", "", main=True)], halign=Gtk.Align.END)
        self.following = keyboard.wanted(kiosk.settings) == keyboard.of_language(language)
        self.by_hand = self.keyboards.connect("changed", self._chosen_by_hand)
        self.keyboards.connect("changed", self._keyboard_changed)
        self.languages.connect("changed", self.translate)

    def _chosen_by_hand(self, _: Gtk.ComboBoxText) -> None:
        self.following = False

    def _keyboard_changed(self, _: Gtk.ComboBoxText) -> None:
        self.trials.append(asyncio.ensure_future(keyboard.use(self.keyboards.get_active_id())))

    def translate(self, _: Gtk.ComboBoxText | None = None) -> None:
        code = self.languages.get_active_id()
        say = texts.Texts(code)
        keys = ("REGION_T", "REGION", "F_LANGUAGE", "F_KEYBOARD")
        for made, key in zip((self.heading, self.intro, *self.titles), keys):
            made.set_text(say.show(key))
        self.trying.set_placeholder_text(say.show("REGION_TRY"))
        self.buttons.get_children()[0].set_label(say.show("NEXT"))
        if self.following:
            self.keyboards.handler_block(self.by_hand)
            self.keyboards.set_active_id(keyboard.of_language(code))
            self.keyboards.handler_unblock(self.by_hand)

    def lay_out(self) -> None:
        grid = Gtk.Grid(column_spacing=dp(16), row_spacing=dp(10), margin_top=dp(10))
        widgets = (self.languages, self.keyboards, self.trying)
        for at, (title, widget) in enumerate(zip((*self.titles, None), widgets)):
            titled(grid, at, title, widget)
        self.translate()
        self.languages.connect("map", lambda w: w.grab_focus())
        self.page.show(icon("globe", size=46), self.heading, self.intro, grid, self.buttons)


async def choose(kiosk: "Kiosk") -> tuple[str, str]:
    """(language, keyboard). The keyboard follows the language until one is chosen by hand; it is set at once, to be
    tried."""
    with Page(kiosk.display, 520) as page:
        region = Region(kiosk, page)
        region.lay_out()
        try:
            await page.wait()
            return region.languages.get_active_id(), region.keyboards.get_active_id()
        finally:
            await asyncio.gather(*region.trials, return_exceptions=True)
            kiosk.layout = ""  # the keyboard on trial goes: the next reload sets the one of the settings
