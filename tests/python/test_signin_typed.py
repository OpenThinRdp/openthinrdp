"""The sign-in screen and what follows it, on a real screen (Xvfb): typed and pressed as a person does. The session is a
stand-in."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fakes
from gi.repository import Gtk
from otr import client
from otr.kiosk import offer, signin, state
from otr.kiosk.screens.login import Way
from otr.session.run import Result
from otr.signin import people
from signin_room import SignInRoom


class Typed(SignInRoom):
    def test_the_same_content_written_again_leaves_the_page(self) -> None:
        self.results = [Result.SIGN_IN]

        async def person() -> None:
            await self.see("Sign in")
            before = self.entries()
            before[0].set_text("al")
            before[1].set_text("secr")
            self.kiosk.changed.set()
            await self.until(lambda: not self.kiosk.changed.is_set())
            await asyncio.sleep(0.3)
            self.assertEqual(self.entries(), before)
            await self.press("Sign in")

        with mock.patch.object(signin.x11, "idle", lambda: 100.0):
            self.go(person())
        self.assertEqual([(w.user, w.secret) for w in self.sessions], [("al", "secr")])

    def test_what_is_typed_is_still_there_on_the_page_drawn_anew(self) -> None:
        self.enrolled()
        self.answers["signin.find"] = client.Answer(lines=["password p1 till", "kept"])
        self.results = [Result.SIGN_IN]

        async def person() -> None:
            await self.see("Sign in")
            user, password = self.entries()
            user.set_text("al")
            password.set_text("secr")
            self.values["CLOCK"] = "12"
            await self.written(password)
            self.assertEqual([e.get_text() for e in self.entries()], ["al", "secr"])
            password = self.entries()[-1]
            self.values |= {"SIGNIN": "pin", "SIGNIN_DESKTOP": "personal"}
            await self.written(password)
            self.assertEqual([e.get_text() for e in self.entries()], ["al", ""])  # a password is no PIN
            self.entries()[-1].set_text("482915")
            await self.press("Sign in")

        with mock.patch.object(signin.x11, "idle", lambda: 100.0):
            self.go(person(), times=3)
        self.assertEqual([who.user for who in self.sessions], ["till"])
        self.assertEqual(self.screen.memory.typed, {})  # nothing typed is kept once it was used

    def test_a_badge_read_and_its_pin_are_still_there_on_the_page_drawn_anew(self) -> None:
        self.badge()
        fakes.patch_all(self, [(offer, "way", lambda _: Way.BADGE_PIN)])
        self.results = [Result.SIGN_IN]
        secrets: list[object] = []

        async def request(operation: str, **fields: object) -> client.Answer:
            secrets.append(fields.get("secret"))
            return client.Answer(lines=["password p1 carol", "kept"])

        async def person() -> None:
            await self.see("badge")
            self.kiosk.badges.put_nowait("11111")
            await self.until(self.entries)
            pin = self.entries()[-1]
            pin.set_text("4829")
            self.values["CLOCK"] = "12"
            await self.written(pin)
            self.assertEqual(self.entries()[-1].get_text(), "4829")
            await self.press("Sign in")

        with mock.patch.object(signin.x11, "idle", lambda: 100.0), mock.patch.object(client, "request", request):
            self.go(person(), times=2)
        self.assertEqual(secrets, ["11111+4829"])

    def test_a_new_kiosk_ends_the_page_though_nothing_on_it_changed(self) -> None:
        async def person() -> None:
            await self.see("Sign in")
            self.kiosk.changed.set()

        with (
            mock.patch.object(signin.x11, "idle", lambda: 100.0),
            mock.patch.object(state.Kiosk, "replaced", True),
        ):
            self.go(person())
        self.assertEqual(self.sessions, [])

    def test_the_password_remembered_signs_in_once(self) -> None:
        self.values["REMEMBER_PASSWORD"] = "on"
        self.answers["password.get"] = client.Answer(lines=["bob\tsecret"])
        self.results = [Result.SIGN_IN]
        self.go()
        self.assertEqual([(w.user, w.secret) for w in self.sessions], [("bob", "secret")])
        self.assertFalse(self.screen.first)

    def test_no_user_is_said(self) -> None:
        async def person() -> None:
            await self.type("", "x")
            await self.see("Type the user name.")
            await self.press("OK")

        self.go(person())
        self.assertEqual(self.sessions, [])

    def test_the_pin_is_asked_by_name_with_the_field_active(self) -> None:
        self.enrolled()
        self.values |= {"SIGNIN": "pin", "SIGNIN_DESKTOP": "station", "DEFAULT_USER": "till"}
        self.answers["signin.find"] = client.Answer(lines=["password p1 till", "kept"])
        self.results = [Result.SIGN_IN]

        async def person() -> None:
            await self.see("PIN")
            user, pin = (w for w in self.shown() if isinstance(w, Gtk.Entry))
            self.assertEqual((user.get_text(), user.get_editable(), pin.get_text()), ("till", False, ""))
            pin.set_text("482915")
            await self.press("Sign in")

        self.go(person())
        self.assertEqual([who.user for who in self.sessions], ["till"])

    def test_a_station_without_its_user_asks_the_password_not_a_pin_that_opens_nothing(self) -> None:
        self.enrolled()
        self.values |= {"SIGNIN": "pin", "SIGNIN_DESKTOP": "station"}
        self.results = [Result.SIGN_IN]
        self.go(self.type("jane", "pw"))
        self.assertEqual([(who.user, who.secret) for who in self.sessions], [("jane", "pw")])
        self.assertNotIn("signin.find", self.asked)

    def enrolled(self) -> None:
        """Somebody is enrolled for a PIN, and there is a TPM (any character device is one here)."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        person = Path(folder.name, "p1")
        person.mkdir()
        (person / "user").write_text("till")
        fakes.patch_all(self, ((people, "PEOPLE", Path(folder.name)), (offer, "TPM", Path("/dev/null"))))


if __name__ == "__main__":
    unittest.main()
