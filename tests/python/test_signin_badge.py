"""The sign-in screen and what follows it, on a real screen (Xvfb): typed and pressed as a person does. The session is a
stand-in."""

import asyncio
import unittest
from unittest import mock

from gi.repository import Gtk
from otr import client, connect
from otr.freerdp import Who
from otr.kiosk import offer, signin
from otr.session.run import Result
from signin_room import SignInRoom


class Badge(SignInRoom):
    def test_a_badge_signs_in_and_the_next_one_ends_the_session(self) -> None:
        self.badge()
        self.answers["signin.find"] = client.Answer(lines=["password p1 carol", "kept"])
        self.results = [Result.BADGE, Result.SIGN_IN]
        shown = self.session

        async def session(who: Who, *_: object) -> Result:
            if not self.sessions:
                self.kiosk.badges.put_nowait("22222")  # during the first session
            return await shown(who)

        async def person() -> None:
            await self.see("badge")
            self.kiosk.badges.put_nowait("11111")

        with mock.patch.object(signin.run, "session", session):
            self.go(person(), times=2)
        self.assertEqual(
            [(w.user, w.secret, w.kind, w.person) for w in self.sessions], [("carol", "kept", "password", "p1")] * 2
        )

    def test_a_badge_nobody_asked_for_does_not_sign_in_later(self) -> None:
        """Read during a session with the password, or while a screen that does not ask for it was up: thrown away."""
        self.badge()
        self.answers["signin.find"] = client.Answer(lines=["password p1 carol", "kept"])
        self.results = [Result.SIGN_IN, Result.SIGN_IN]
        shown = self.session
        looked: list[str] = []
        request = self.request

        async def asked(operation: str, **fields: object) -> client.Answer:
            if operation == "signin.find":
                looked.append(str(fields["secret"]))
            return await request(operation, **fields)

        async def session(who: Who, *_: object) -> Result:
            if not self.sessions:
                self.kiosk.badges.put_nowait("22222")  # not what ended it
            return await shown(who)

        async def person() -> None:
            await self.see("badge")
            self.kiosk.badges.put_nowait("11111")
            while not self.sessions:
                await asyncio.sleep(0.02)
            await self.see("badge")
            self.kiosk.badges.put_nowait("33333")  # one kept would be looked up before this one

        with (
            mock.patch.object(signin.run, "session", session),
            mock.patch.object(signin.x11, "idle", lambda: 100.0),
            mock.patch.object(client, "request", asked),
        ):
            self.go(person(), times=2)
        self.assertEqual(looked, ["11111", "33333"])

    def test_a_wrong_badge_waits(self) -> None:
        self.badge()
        self.answers["signin.find"] = client.Answer(code=4, lines=["150"])

        async def person() -> None:
            await self.see("badge")
            self.kiosk.badges.put_nowait("11111")
            await self.see("try again in 3 min")
            await self.press("OK")

        self.go(person())
        self.assertEqual(self.sessions, [])

    def test_changed_settings_are_drawn_when_nobody_types(self) -> None:
        self.values["DEFAULT_USER"] = "one"

        async def person() -> None:
            await self.see("Sign in")
            self.values["DEFAULT_USER"] = "two"
            self.kiosk.changed.set()
            await self.until(lambda: [w.get_text() for w in self.shown() if isinstance(w, Gtk.Entry)][:1] == ["two"])
            await self.type("two", "")
            self.results = [Result.SIGN_IN]
            await self.type("two", "x")

        with mock.patch.object(signin.x11, "idle", lambda: 100.0):
            self.go(person(), times=2)
        self.assertEqual([w.user for w in self.sessions], ["two"])

    def test_the_page_of_the_kiosk_opens_when_nobody_is_there(self) -> None:
        self.values |= {"WEB_BUTTON": "kiosk", "KIOSK_URL": "https://example.test/"}
        opened = mock.AsyncMock()
        with (
            mock.patch.object(signin.browser, "show", opened),
            mock.patch.object(connect, "lacking", mock.AsyncMock(return_value="")),
            mock.patch.object(signin.x11, "idle", lambda: 100.0),
            mock.patch.object(signin, "Memory", lambda: offer.Memory(page_wait=1)),
        ):
            self.go()
        self.assertEqual(opened.await_args.args[1:], ("https://example.test/", "kiosk"))
        self.assertEqual(self.screen.memory.page_wait, 30)  # it closed at once: the next one waits


if __name__ == "__main__":
    unittest.main()
