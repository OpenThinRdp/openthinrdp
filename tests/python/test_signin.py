"""The sign-in screen and what follows it, on a real screen (Xvfb): typed and pressed as a person does. The session is a
stand-in."""

import asyncio
import tempfile
import unittest
from collections.abc import Callable, Coroutine
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

import fakes
from fakes import layers
from gi.events import GLibEventLoopPolicy
from gi.repository import Gtk
from otr import client, conf, connect, x11
from otr.freerdp import Who
from otr.kiosk import offer, signin, state
from otr.kiosk.monitors import Monitor, Monitors
from otr.kiosk.screens.login import Way
from otr.session.run import Result
from otr.signin import people
from otr.texts import Texts

SETTINGS = {
    "LANGUAGE": "en",
    "BROKER": "rdbroker.example.test",
    "SETUP": "domain",
    "SHUTDOWN_SECS": "10",
    "BG_TOP": "#1b2733",
    "BG_BOTTOM": "#000000",
}
SCREEN = [Monitor("DP-1", True, (0, 0), 1280)]


def widgets(top: Gtk.Widget) -> list[Gtk.Widget]:
    found: list[Gtk.Widget] = [top]
    if isinstance(top, Gtk.Container):
        top.forall(lambda child: found.extend(widgets(child)))
    return found


class SignIn(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.run_folder = Path(folder.name)
        self.values = dict(SETTINGS)
        self.sessions: list[Who] = []
        self.results: list[Result] = []
        self.busy: list[bool] = []
        self.asked: list[str] = []
        self.said: list[str] = []
        self.answers: dict[str, client.Answer] = {}
        fakes.patch_all(
            self,
            (
                (signin, "READY", self.run_folder / "ready"),
                (signin.paths, "KIOSK_RUN", self.run_folder),
                (state, "Layers", SimpleNamespace(now=self.layers)),
                (signin.events, "event", self.said.append),
                (client, "request", self.request),
                (signin.run, "session", self.session),
                (Monitors, "arrange", mock.AsyncMock(return_value=SCREEN)),
                (state.keyboard, "use", mock.AsyncMock()),
                (signin.power, "STOPPING", 0),
            ),
        )

    def layers(self) -> conf.Layers:
        return layers(**self.values)

    async def request(self, operation: str, **_: object) -> client.Answer:
        self.asked.append(operation)
        return self.answers.get(operation, client.Answer())

    async def session(self, who: Who, *_: object) -> Result:
        self.sessions.append(who)
        self.busy.append(self.kiosk.busy)
        return self.results.pop(0)

    # the person

    def shown(self) -> list[Gtk.Widget]:
        return [w for w in widgets(self.kiosk.display.windows[0]) if w.get_mapped()]

    async def see(self, text: str) -> Gtk.Widget:
        """The button or the text with these words, once it is on the screen."""
        async with asyncio.timeout(5):
            while True:
                for widget in self.shown():
                    if isinstance(widget, (Gtk.Button, Gtk.Label)) and text in (widget.get_label() or ""):
                        return widget
                await asyncio.sleep(0.02)

    async def press(self, text: str) -> None:
        widget = await self.see(text)
        while not isinstance(widget, Gtk.Button):
            widget = widget.get_parent()
        widget.clicked()

    async def until(self, true: Callable[[], object]) -> None:
        """Looked at until it holds: the limit is for a screen that never gets there."""
        async with asyncio.timeout(5):
            while not true():
                await asyncio.sleep(0.02)

    async def type(self, user: str, secret: str) -> None:
        await self.see("Sign in")
        entries = [w for w in self.shown() if isinstance(w, Gtk.Entry)]
        entries[0].set_text(user)
        entries[-1].set_text(secret)
        await self.press("Sign in")

    def go(self, *turns: Coroutine[Any, Any, None], times: int = 1) -> None:
        """TIMES turns of the kiosk, while the person does the rest."""

        async def both() -> None:
            async with asyncio.timeout(20), asyncio.TaskGroup() as tasks:
                tasks.create_task(kiosk())
                for turn in turns:
                    tasks.create_task(turn)

        async def kiosk() -> None:
            for _ in range(times):
                await self.screen.turn()

        async def start() -> None:
            kept = Monitors()
            kept.connected = SCREEN
            self.kiosk = state.Kiosk(self.layers(), kept)
            self.screen = signin.SignInScreen(self.kiosk)
            await both()

        GLibEventLoopPolicy().get_event_loop().run_until_complete(start())

    # what happens

    def test_a_session_then_back_to_the_sign_in_with_the_same_person(self) -> None:
        self.results = [Result.OVER]

        async def person() -> None:
            await self.type("alice", "pa|ss")
            await self.see("Session ended")
            await self.press("Connect")

        self.go(person())
        self.assertEqual([(w.user, w.secret, w.kind) for w in self.sessions], [("alice", "pa|ss", "")])
        self.assertEqual(self.screen.memory.user, "alice")
        self.assertNotIn("power.off", self.asked)

    def test_nobody_answers_after_the_session_and_the_device_switches_off(self) -> None:
        self.values["SHUTDOWN_SECS"] = "1"
        self.results = [Result.OVER]
        self.go(self.type("alice", "x"))
        self.assertIn("power.off", self.asked)
        self.assertIn("power off (after the session ended)", self.said)

    def test_a_session_taken_elsewhere_can_be_taken_back(self) -> None:
        self.results = [Result.ELSEWHERE, Result.SIGN_IN]

        async def person() -> None:
            await self.type("alice", "x")
            await self.press("Resume here")

        self.go(person())
        self.assertEqual(len(self.sessions), 2)

    def test_a_session_elsewhere_is_taken_only_when_confirmed(self) -> None:
        for pressed, connected in (("CANCEL", []), ("CONNECT_ANYWAY", [True])):
            with self.subTest(pressed), mock.patch.object(signin.elsewhere, "of", lambda _: "till-2"):
                self.sessions.clear()
                self.busy.clear()
                self.results = [Result.SIGN_IN]

                async def person(pressed: str = pressed) -> None:
                    await self.type("alice", "x")
                    words = Texts("en").show(pressed)  # the question says them too
                    await self.see(words)
                    next(w for w in self.shown() if isinstance(w, Gtk.Button) and w.get_label() == words).clicked()

                self.go(person())
                # nothing comes above a session (notices, switching off), and the screen is free again after it
                self.assertEqual((self.busy, self.kiosk.busy), (connected, False))

    def entries(self) -> list[Gtk.Entry]:
        return [w for w in self.shown() if isinstance(w, Gtk.Entry)]

    async def written(self, was: Gtk.Entry) -> None:
        """A file the page is drawn from was written: WAS is waited to go, a field of the page drawn anew."""
        self.kiosk.changed.set()
        await self.until(lambda: self.entries() and self.entries()[-1] != was)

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

    def badge(self) -> None:
        self.values |= {"SIGNIN": "badge", "SIGNIN_DESKTOP": "personal"}
        fakes.patch_all(self, [(offer, "way", lambda _: offer.Way.BADGE)])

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


class X(unittest.TestCase):
    def test_a_key_pressed_is_input(self) -> None:
        before = x11.idle()
        x11.press("F5")
        self.assertLess(x11.idle(), before + 0.5)
        self.assertLess(x11.idle(), 0.5)


if __name__ == "__main__":
    unittest.main()
