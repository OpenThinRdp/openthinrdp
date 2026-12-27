"""The screens beside the sign-in on a real screen (Xvfb): pressed and read as a person does, their answers checked.
otrd is a stand-in.

With OTR_SHOTS=folder each screen is also photographed there.
"""

import asyncio
import unittest
from collections.abc import Callable, Coroutine
from typing import Any
from unittest import mock

from gi.repository import Gtk
from otr import client, connect
from otr.kiosk import signin, state
from otr.kiosk.screens import (
    ask,
    region,
    settings,
    text,
)
from recorder import stand_in
from screens_room import ScreensRoom


class Waiting(ScreensRoom):
    # what goes on is said

    def test_the_wait_for_the_network_before_the_page_of_the_kiosk_can_be_cancelled(self) -> None:
        self.values.update(WEB_BUTTON="kiosk", KIOSK_URL="https://example.test/")
        self.patch(
            (connect, "lacking", mock.AsyncMock(return_value="cable")),
            (signin.browser, "show", mock.AsyncMock()),
        )
        made: list[signin.SignInScreen] = []

        async def page(kiosk: state.Kiosk) -> None:
            made.append(signin.SignInScreen(kiosk))
            await made[0]._page()

        async def person() -> None:
            await self.see("Waiting for the network")
            await self.shot("network-wait")
            await self.press("Cancel")

        self.go(page, person())
        stand_in(signin.browser.show).assert_not_awaited()
        self.assertTrue(made[0].memory.used)

    def test_the_diagnostics_and_the_check_of_a_new_address_are_said_while_they_run(self) -> None:
        seen_it: list[str] = []

        async def until_seen() -> None:
            while not seen_it:
                await asyncio.sleep(0.02)

        async def report(kiosk: state.Kiosk) -> str:
            await until_seen()
            return "the report"

        async def diagnose(server: str) -> str:
            await until_seen()
            return "rdp-answers"

        self.patch((text.diagnostics, "report", report), (settings.connect, "diagnose", diagnose))

        def seen(words: str, then: str) -> Coroutine[Any, Any, None]:
            async def person() -> None:
                await self.see(words)
                seen_it.append(words)
                await self.press(then)

            return person()

        self.go(text.show_diagnostics, seen("Collecting the diagnostics", "Close"))
        seen_it.clear()
        self.go(lambda kiosk: settings._check(kiosk, "pc.example.test"), seen("Looking for pc.example.test", "OK"))

    def test_a_folder_that_could_not_be_tried_is_said(self) -> None:
        self.answers["folder.test"] = client.Answer(code=1)

        async def person() -> None:
            await self.press("Management")
            await self.press("Test")
            await self.see("could not be tried")
            await self.shot("settings-folder-failed")
            await self.press("Close")

        self.go(settings.show, person())

    def test_the_keyboard_on_trial_is_taken_off(self) -> None:
        tried: list[str] = []

        async def use(layout: str) -> None:
            await asyncio.sleep(0.3)
            tried.append(layout)

        self.patch((state.keyboard, "use", use))

        async def person() -> None:
            await self.see("Next")
            (await self.field("Language")).set_active_id("it")
            await self.press("Avanti")

        async def screen(kiosk: state.Kiosk) -> tuple[list[str], str]:
            kiosk.layout = "us"
            await region.choose(kiosk)
            return list(tried), kiosk.layout

        self.assertEqual(self.go(screen, person()), (["it"], ""))

    # otr-ask

    def test_otr_ask_ends_with_the_code_of_the_button_or_70(self) -> None:
        question: Callable[[float], Callable[[Any], Any]] = lambda seconds: (
            lambda _: ask.ask("Remote screen", "Allow?", ["No:11", "Yes:0"], 0, seconds)
        )

        async def no() -> None:
            await self.see("Allow?")
            await self.shot("ask")
            await self.press("No")

        self.assertEqual(self.go(question(0), no()), 11)
        self.assertEqual(self.go(question(0.3), asyncio.sleep(0)), 70)

    def test_otr_ask_keeps_the_notice_while_its_file_is_there(self) -> None:
        file = self.folder / "on"
        file.touch()
        self.patch((ask, "LOOK_EVERY", 0.05))

        async def person() -> None:
            await self.see("being watched")
            await self.shot("remote-frame")
            await self.press("Hide")
            await self.until(lambda: not [w for w in self.shown() if isinstance(w, Gtk.Button)])
            file.unlink()

        self.assertEqual(self.go(lambda _: ask.toast("Your screen is being watched", "Hide", file), person()), 0)


if __name__ == "__main__":
    unittest.main()
