"""The sign-in screen and what follows it, on a real screen (Xvfb): typed and pressed as a person does. The session is a
stand-in."""

import unittest
from unittest import mock

from gi.repository import Gtk
from otr import x11
from otr.kiosk import signin
from otr.session.run import Result
from otr.texts import Texts
from signin_room import SignInRoom


class Sessions(SignInRoom):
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


class X(unittest.TestCase):
    def test_a_key_pressed_is_input(self) -> None:
        before = x11.idle()
        x11.press("F5")
        self.assertLess(x11.idle(), before + 0.5)
        self.assertLess(x11.idle(), 0.5)


if __name__ == "__main__":
    unittest.main()
