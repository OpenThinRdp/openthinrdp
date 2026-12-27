"""The sign-in screen: the card with user and password, PIN or badge; around it the corners (corners.py)."""

import asyncio
import enum
from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

from gi.repository import Gtk

from ...texts import Texts
from .corners import Around, Choice, around
from .display import Display, Page
from .fields import Field, edits
from .password import secret
from .style import dp, pixels
from .widgets import button, column, label, styled

BADGE_WAITS = 30  # seconds: a badge without its PIN is forgotten


class Way(enum.Enum):
    """How the person says who they are."""

    PASSWORD = "password"
    PIN = "pin"
    BADGE = "badge"
    BADGE_PIN = "badge-pin"

    @property
    def badge(self) -> bool:
        return self in (Way.BADGE, Way.BADGE_PIN)


@dataclass(frozen=True)
class SignIn:
    user: str
    secret: str  # for a badge with a PIN, both with a + between
    server: str


@dataclass(frozen=True)
class Offer:
    """What the sign-in screen asks and shows."""

    around: Around
    way: Way = Way.PASSWORD
    user: str = ""
    user_fixed: bool = False  # the desktop belongs to the place, not to who signs in
    servers: Sequence[str] = ()  # more than one: the person chooses
    server: str = ""  # the one chosen last
    other_way: str = ""  # the text of the button for the other way of signing in
    note: str = ""


def _field(name: str, entry: Gtk.Entry) -> Gtk.Box:
    """Its name above it: GTK hides the placeholder of the field that has the focus, just when it is needed."""
    return column(label(name, "field", left=True), entry, gap=4)


class Card:
    def __init__(self, page: Page, offer: Offer, say: Texts, typed: dict[str, str]) -> None:
        """TYPED: what edits() said of the card this one takes the place of."""
        self.page, self.offer, self.say = page, offer, say
        self.badge = typed.get("badge", "") if offer.way.badge else ""  # shown, and waiting for its PIN
        self.user = Gtk.Entry(text=offer.user)
        if offer.user_fixed:
            self.user.set_editable(False)
            styled(self.user, "readonly").set_can_focus(False)
        pin = offer.way in (Way.PIN, Way.BADGE_PIN)
        self.secret = secret(Gtk.Entry(input_purpose=Gtk.InputPurpose.PIN if pin else Gtk.InputPurpose.PASSWORD))
        self.typed = _field(say.show("SPIN" if pin else "PASSWORD"), self.secret)
        self.server = Gtk.ComboBoxText()
        for server in offer.servers:
            self.server.append(server, server)
        self.server.set_active_id(offer.server if offer.server in offer.servers else next(iter(offer.servers), None))
        # the secret goes by the way of signing in: a password typed is no PIN
        self.fields = {
            "server": Field(self.server, lambda: self.server.get_active_id() or "", self.server.get_active_id() or ""),
            offer.way.value: Field(self.secret, self.secret.get_text, ""),
        }
        if not offer.user_fixed:
            self.fields["user"] = Field(self.user, self.user.get_text, offer.user)
            self.user.set_text(typed.get("user", offer.user))
        self.secret.set_text(typed.get(offer.way.value, ""))
        if typed.get("server") in offer.servers:
            self.server.set_active_id(typed["server"])
        self.button = button(say.show("SIGNIN"), "signin", self.sign_in)
        self.asked, self.problem = label(say.show("SBADGE_SHOW"), "note", chars=46), label("", "result-err", chars=46)
        self.user.connect("activate", lambda _: self.secret.grab_focus())
        self.secret.connect("activate", lambda _: self.sign_in())
        self._fill()

    def _fill(self) -> None:
        offer, card = self.offer, self.page.card
        if not self.page.has_picture and (
            logo := pixels(self.page.display.look.logo, 240, 90)
        ):  # never the same mark twice
            card.add(Gtk.Image.new_from_pixbuf(logo))
        card.add(label(self.say.show("LOGIN_HEADING"), "heading"))
        if len(offer.servers) > 1:
            card.add(self.server)
        if offer.user_fixed or not offer.way.badge:
            card.add(_field(self.say.show("USER"), self.user))
        if offer.way.badge:
            card.add(self.asked)
        self.button.set_margin_top(dp(6))
        for widget in (self.typed, self.button):
            card.add(widget)
            widget.show_all()
            widget.set_no_show_all(True)
        self._ask_of_badge()
        if offer.other_way:
            card.add(button(offer.other_way, "other", lambda: self.page.answer(Choice.OTHER_WAY), focus=False))
        if offer.note:
            card.add(label(offer.note, "note", chars=46))
        card.add(self.problem)
        self.problem.set_no_show_all(True)

    def edits(self) -> dict[str, str]:
        return edits(self.fields) | ({"badge": self.badge} if self.badge else {})

    def focus(self) -> None:
        if not self.offer.way.badge:
            (self.secret if self.user.get_text() or self.offer.user_fixed else self.user).grab_focus()
        elif self.badge:
            self.secret.grab_focus()

    def _ask_of_badge(self) -> None:
        """With a badge, the PIN and the button come once it is read."""
        self.asked.set_text(self.say.show("SBADGE_THEN_PIN" if self.badge else "SBADGE_SHOW"))
        for widget in (self.typed, self.button):
            widget.set_visible(not self.offer.way.badge or bool(self.badge))

    def sign_in(self) -> None:
        typed = self.secret.get_text()
        if typed:
            self.send(f"{self.badge}+{typed}" if self.badge else typed)
        else:
            self.secret.grab_focus()

    def send(self, secret_text: str) -> None:
        user = self.user.get_text().strip()
        if user.isprintable():
            self.page.answer(SignIn(user, secret_text, self.server.get_active_id() or ""))
        else:
            self.problem.set_text(self.say.show("SIGNIN_BAD_USER"))
            self.problem.show()

    async def badges(self, shown: "asyncio.Queue[str]") -> None:
        """A badge signs in, or asks its PIN: another one takes its place, and it is forgotten if nobody types."""
        while True:
            try:
                async with asyncio.timeout(BADGE_WAITS if self.badge else None):
                    self.badge = await shown.get()
            except TimeoutError:
                self.badge = ""
            if self.badge and self.offer.way is Way.BADGE:
                self.send(self.badge)
                self.badge = ""
            self.secret.set_text("")
            self._ask_of_badge()
            if self.badge:
                self.secret.grab_focus()


async def sign_in(
    display: Display, say: Texts, offer: Offer, badges: "asyncio.Queue[str]", typed: dict[str, str]
) -> SignIn | Choice:
    """TYPED: put back in the page, and what is typed in it when it goes."""
    with Page(display, 400) as page:
        card = Card(page, offer, say, typed)
        around(page, offer.around, say)
        page.show()
        card.focus()
        try:
            return await _answered(page, card, badges)
        finally:
            typed.clear()
            typed.update(card.edits())


async def _answered(page: Page, card: Card, badges: "asyncio.Queue[str]") -> SignIn | Choice:
    """What the person does with the page, the badges read meanwhile."""
    async with asyncio.TaskGroup() as tasks:
        reader = tasks.create_task(card.badges(badges)) if card.offer.way.badge else None
        answer = cast("SignIn | Choice", await page.wait())
        if reader:
            reader.cancel()
    return answer
