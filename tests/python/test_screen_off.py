"""The screen switched off when nobody uses the kiosk (SCREEN_OFF_MINUTES): a real X server, a real field and button
under the black window, keyboard and mouse moved by xdotool. A minute lasts half a second here."""

import asyncio
import subprocess
import unittest
from collections.abc import Callable, Coroutine
from types import SimpleNamespace
from typing import Any
from unittest import mock

import fakes
from gi.events import GLibEventLoopPolicy
from gi.repository import Gdk, Gtk
from otr import device, shell, x11
from otr.kiosk import screen_off

MINUTE = 0.5


async def hands(*arguments: str) -> None:
    """What a person does with mouse and keyboard."""
    process = await asyncio.create_subprocess_exec("xdotool", *arguments)
    await process.wait()


async def pause(seconds: float = 0.6) -> None:
    await asyncio.sleep(seconds)


def black() -> bool:
    """What is on the screen, at a corner of it."""
    pixel = Gdk.pixbuf_get_from_window(Gdk.get_default_root_window(), 3, 3, 1, 1).get_pixels()
    return tuple(pixel[:3]) == (0, 0, 0)


async def until(said: Callable[[], bool], seconds: float = 5) -> bool:
    async with asyncio.timeout(seconds):
        while not said():
            await asyncio.sleep(0.05)
    return True


class ScreenOffTest(unittest.TestCase):
    def setUp(self) -> None:
        for owner, name, value in ((screen_off, "MINUTE", MINUTE), (screen_off, "LOOK", 0.05)):
            patcher = mock.patch.object(owner, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.updating: int | None = None
        self.asked: list[str] = []  # what X was told about the monitors
        real = shell.answer

        async def answer(*command: str) -> str:
            self.asked.append(" ".join(command))
            return await real(*command)

        for owner, name, stand_in in ((shell, "answer", answer), (device, "updating", lambda: self.updating)):
            stood_in = mock.patch.object(owner, name, stand_in)
            stood_in.start()
            self.addCleanup(stood_in.stop)
        self.kiosk: Any = SimpleNamespace(settings=fakes.layers(SCREEN_OFF_MINUTES="1"), busy=False, browsing=False)
        self.pressed = 0
        self.entry, self.button = Gtk.Entry(), Gtk.Button(label="Shut down")
        self.button.connect("clicked", lambda _: setattr(self, "pressed", self.pressed + 1))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.pack_start(self.entry, False, False, 0)
        box.pack_start(self.button, True, True, 0)
        self.window = Gtk.Window(title="page")
        self.window.add(box)
        self.window.set_default_size(1280, 800)
        self.window.show_all()
        self.window.present()
        self.addCleanup(self.window.destroy)
        # a key a failed test left down would repeat into all the others
        self.addCleanup(subprocess.run, ["xdotool", "keyup", "a"], check=False)

    def go(self, work: Callable[[], Coroutine[Any, Any, None]]) -> None:
        """WORK while the kiosk watches, with the pointer on the button and the keys going to the field."""

        async def beside() -> None:
            # before the page is drawn the screen is black without a shade: black() would say yes before the shade is up
            await until(lambda: not black())
            await hands("mousemove", "600", "400")
            self.entry.grab_focus()
            watching = asyncio.create_task(screen_off.watch(self.kiosk))
            try:
                async with asyncio.timeout(20):
                    await work()
            finally:
                watching.cancel()
                await asyncio.gather(watching, return_exceptions=True)

        GLibEventLoopPolicy().get_event_loop().run_until_complete(beside())

    def test_the_key_that_brings_the_screen_back_is_not_typed(self) -> None:
        async def work() -> None:
            await until(black)
            self.assertIn("xset dpms 0 0 0 +dpms dpms force off", self.asked)
            await hands("key", "a")
            await until(lambda: not black())
            await pause(0.2)
            self.assertEqual(self.entry.get_text(), "")
            self.assertEqual(self.asked[-1], "xset s off -dpms s noblank")
            await hands("key", "b")
            await pause(0.2)
            self.assertEqual(self.entry.get_text(), "b")

        self.go(work)

    def test_a_key_held_down_keeps_the_field_empty_until_it_is_released(self) -> None:
        async def work() -> None:
            await until(black)
            await hands("keydown", "a")
            await pause(1.5)  # longer than X waits before it repeats a key
            self.assertTrue(black())
            await hands("keyup", "a")
            await until(lambda: not black())
            await pause(0.2)
            self.assertEqual(self.entry.get_text(), "")

        self.go(work)

    def test_enter_and_the_click_that_wake_the_screen_press_nothing(self) -> None:
        async def work() -> None:
            self.button.grab_focus()
            await until(black)
            await hands("key", "Return")
            await until(lambda: not black())
            await until(black)  # left alone again, it goes off again
            await hands("click", "1")
            await until(lambda: not black())
            await pause(0.2)
            self.assertEqual(self.pressed, 0)
            await hands("click", "1")
            await pause(0.2)
            self.assertEqual(self.pressed, 1)

        self.go(work)

    def test_the_mouse_moved_brings_the_screen_back(self) -> None:
        async def work() -> None:
            await until(black)
            await hands("mousemove", "700", "500")
            await until(lambda: not black())

        self.go(work)

    def test_what_x_is_told_of_a_badge_or_a_question_brings_the_screen_back(self) -> None:
        async def work() -> None:
            for wait in (0, MINUTE):  # as soon as it is off, and later
                await until(black)
                await pause(wait)
                x11.wake()
                await until(lambda: not black())

        self.go(work)

    def test_never_with_0_and_without_the_setting(self) -> None:
        for settings in ({"SCREEN_OFF_MINUTES": "0"}, {}):

            async def work() -> None:
                await pause(MINUTE * 4)
                self.assertFalse(black())
                self.assertEqual(self.asked, [])

            with self.subTest(settings=settings):
                self.kiosk.settings = fakes.layers(**settings)
                self.go(work)

    def test_never_during_a_session_a_web_page_or_an_update(self) -> None:
        def start(what: str, on: bool) -> None:
            if what == "update":
                self.updating = 10 if on else None
            else:
                setattr(self.kiosk, what, on)

        async def work() -> None:
            for what in ("busy", "browsing", "update"):
                with self.subTest(what=what):
                    start(what, True)
                    await pause(MINUTE * 3)
                    self.assertFalse(black())
                    start(what, False)
                    await pause(MINUTE / 2)  # counted again from here, not from the last key
                    self.assertFalse(black())
                    await until(black)
                    start(what, True)  # one that begins while the screen is off lights it
                    await until(lambda: not black())
                    self.assertEqual(self.asked[-1], "xset s off -dpms s noblank")
                    start(what, False)

        self.go(work)

    def test_the_setting_taken_away_lights_the_screen(self) -> None:
        async def work() -> None:
            await until(black)
            self.kiosk.settings = fakes.layers(SCREEN_OFF_MINUTES="0")
            await until(lambda: not black())

        self.go(work)


if __name__ == "__main__":
    unittest.main()
