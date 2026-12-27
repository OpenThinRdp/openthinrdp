"""The screens beside the sign-in on a real screen (Xvfb): pressed and read as a person does, their answers checked.
otrd is a stand-in.

With OTR_SHOTS=folder each screen is also photographed there.
"""

import asyncio
import subprocess
import unittest
from unittest import mock

from gi.repository import Gtk
from otr import client, device
from otr.kiosk import firststart
from otr.kiosk.screens import (
    bluetooth,
    monitors,
    settings,
    text,
    wifi,
)
from otr.kiosk.screens import pin as pin_screen
from otr.session.person import Button, Message
from screens_hands import by_itself, left_alone
from screens_room import ScreensRoom


class LeftAlone(ScreensRoom):
    def test_a_page_left_alone_answers_as_esc(self) -> None:
        (self.folder / "pin").write_text("hash")
        left_alone(self)
        self.assertIsNone(by_itself(self, pin_screen.ask))
        (self.folder / "pin").unlink()
        alone = (
            ("settings", settings.show),
            ("diagnostics", text.show_diagnostics),
            ("wifi", lambda kiosk: wifi.page(kiosk, "")),
            ("bluetooth", lambda kiosk: bluetooth.page(kiosk, "")),
            ("screens", monitors.show),
        )
        for name, screen in alone:
            with self.subTest(name):
                self.assertIsNone(by_itself(self, screen))
        self.assertEqual([n for n, _ in self.asked if n in ("settings.save", "wifi.connect")], [])

    def test_a_message_with_one_button_left_alone_goes_and_the_help_goes_back(self) -> None:
        left_alone(self)
        said = Message("warn", "Saved", "a note")
        self.assertEqual(by_itself(self, lambda kiosk: kiosk.screens.ask(said, [Button("ok", "OK")])), "")
        self.patch((settings.connect, "diagnose", mock.AsyncMock(return_value="off")))
        self.assertFalse(by_itself(self, lambda kiosk: settings._check(kiosk, "pc.example.test")))

    async def escape(self, words: str) -> None:
        """The Esc key on the screen whose button has these words."""
        shown = await self.see(words, Gtk.Button)
        await self.until(shown.has_focus)
        subprocess.run(["xdotool", "key", "Escape"], check=True)  # noqa: ASYNC221 - a real one, GTK drops a made up one

    def test_a_screen_with_a_way_back_takes_esc(self) -> None:
        said = Message("warn", "No network", "Cable out", left="cancel")
        buttons = [Button("cancel", "Cancel", main=True)]
        asked = lambda kiosk: kiosk.screens.ask(said, buttons, seconds=20)
        self.assertEqual(self.go(asked, self.escape("Cancel")), "cancel")

    async def stays(self, words: str) -> None:
        """Still there after many looks at a device nobody touches: then pressed."""
        await self.see(words, Gtk.Button)
        await asyncio.sleep(0.4)
        await self.press(words)

    def test_a_question_and_a_page_during_an_update_stay(self) -> None:
        left_alone(self)
        two = [Button("no", "No"), Button("yes", "Yes")]
        asked = lambda kiosk: kiosk.screens.ask(Message("warn", "", "Which?"), two)
        self.assertEqual(self.go(asked, self.stays("Yes")), "yes")
        self.patch((device, "updating", lambda: 40))
        self.go(monitors.show, self.stays("Cancel"))

    def test_the_folder_being_tried_keeps_the_settings_open(self) -> None:
        left_alone(self, 0)

        async def slow(operation: str, **fields: object) -> client.Answer:
            await asyncio.sleep(0.6)
            return client.Answer(lines=["OK: the folder can be read"])

        self.patch((client, "request", slow))

        async def person() -> None:
            await self.press("Management")
            await self.press("Test")
            await self.see("Testing the folder")  # the try is on its way; a press is input, so idle only from now
            self.idle = 1000
            await self.see("OK: the folder can be read")
            await asyncio.sleep(0.2)
            await self.stays("Close")

        self.go(settings.show, person())

    def test_the_first_start_waits_for_its_person(self) -> None:
        self.values.update(BROKER="", SETUP="workgroup", ANON_STATS="off")
        (self.folder / "selftest.md").write_text("done")
        left_alone(self)
        self.patch(
            (firststart, "TESTED", self.folder / "selftest.md"),
            (firststart.central, "managed", lambda: False),
            (firststart.connect, "lacking", mock.AsyncMock(return_value="")),
        )
        self.go(firststart.run, self.stays("Close"))

    def test_a_terminal_left_alone_is_closed_and_the_events_say_so(self) -> None:
        left_alone(self, 14 * 60)
        self.patch((settings, "TERMINAL", ("sleep", "30")))

        async def person() -> None:
            await self.press("Terminal")
            await asyncio.sleep(0.4)
            self.assertNotIn("closed", " ".join(self.said))  # fifteen minutes, not five
            self.idle = 16 * 60
            while not any("terminal is closed" in line for line in self.said):
                await asyncio.sleep(0.05)

        self.go(settings.show, person())
        self.assertIn("settings: the terminal is closed, nobody at it for 15 min", self.said)


if __name__ == "__main__":
    unittest.main()
