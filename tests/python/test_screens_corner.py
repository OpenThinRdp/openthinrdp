"""The screens beside the sign-in on a real screen (Xvfb): pressed and read as a person does, their answers checked.
otrd is a stand-in.

With OTR_SHOTS=folder each screen is also photographed there.
"""

import asyncio
import sys
import unittest
from unittest import mock

from fake_events import Uevents
from gi.repository import Gdk, Gtk
from gtk_room import widgets
from otr import client, device, hardware, paths, uevents
from otr.freerdp import Who
from otr.kiosk import browser, power, signin, state, work
from otr.kiosk.monitors import Monitor
from otr.kiosk.screens import (
    settings,
    text,
    update,
    usb_corner,
)
from otr.kiosk.screens.display import Display
from recorder import noted
from screens_hands import browser_on_path
from screens_room import ScreensRoom


class Corner(ScreensRoom):
    def test_a_browser_stays_open_until_the_person_closes_it(self) -> None:
        browser_on_path(self)
        opened, closed = self.folder / "opened", self.folder / "closed-by-the-person"
        over_after_the_person: list[bool] = []

        async def screen(kiosk: state.Kiosk) -> None:
            await browser.show(kiosk, "https://example.org/", "browser")
            over_after_the_person.append(closed.exists())

        async def person() -> None:
            while not opened.exists():
                await asyncio.sleep(0.05)
            (self.folder / "close").touch()

        self.go(screen, person())
        self.assertEqual(over_after_the_person, [True], "the screen did not wait for the person")
        self.assertNotIn("--kiosk", opened.read_text())

    def test_what_otrd_could_not_do_is_not_said_done(self) -> None:
        (self.folder / "report.md").write_text("# The report of before\n")
        self.patch((paths, "SELFTEST", self.folder / "report.md"))
        self.answers["hardware.test"] = self.answers["diagnostics.collect"] = client.Answer(code=1)

        async def tested() -> None:
            await self.see("could not be tested")
            await self.press("Close")

        async def sent() -> None:
            await self.press("Send to the administrator")
            await self.see("could not be collected")
            await self.press("Close")

        self.go(text.check_hardware, tested())
        self.go(text.show_diagnostics, sent())

    # beside a session

    def eject(self, answer: client.Answer, said: str) -> None:
        """A stick mounted, a scanner plugged in, the button pressed: SAID is what the corner says then."""
        devices, mounts = self.folder / "bus/usb/devices", self.folder / "mounts"
        devices.mkdir(parents=True)
        mounts.write_text("/dev/sdb1 /media/stick vfat rw 0 0\n")
        self.answers["usb.eject"] = answer
        Uevents.changed = asyncio.Queue()
        listening = asyncio.Event()

        class Listened(Uevents):
            async def next(self) -> dict[str, str]:
                listening.set()  # what was there before has been read
                return await super().next()

        self.patch((hardware, "SYS", self.folder), (usb_corner, "MOUNTS", mounts), (uevents, "Changes", Listened))

        async def person() -> None:
            await listening.wait()
            (devices / "1-2").mkdir()
            (devices / "1-2/product").write_text("Scanner")
            (devices / "1-2/idVendor").write_text("04b8")
            Uevents.changed.put_nowait(None)
            await self.see("Scanner")
            await self.shot("corner")
            button = [w for top in Gtk.Window.list_toplevels() for w in widgets(top) if isinstance(w, Gtk.Button)][-1]
            self.held["usb.eject"] = asyncio.Event()
            button.clicked()
            await self.see("Removing")  # before it has ended
            self.held["usb.eject"].set()
            await self.see(said)
            running.cancel()

        running: asyncio.Task[None]

        async def screen(kiosk: state.Kiosk) -> None:
            nonlocal running
            running = asyncio.create_task(usb_corner.over_session(kiosk))
            await asyncio.wait([running])

        self.go(screen, person())
        self.assertIn("USB in the session: in Scanner", self.said)
        self.assertEqual(self.fields("usb.eject"), {})

    def test_usb_devices_are_said_and_the_stick_ejected(self) -> None:
        self.eject(client.Answer(lines=["BUSY stick"]), "still in use")
        self.assertIn("USB sticks removed from the corner: BUSY stick", self.said)

    def test_a_removal_that_failed_is_not_said_safe(self) -> None:
        # refused, cut by its time limit (one stick done, the other not) or broken: otrd answers a code
        self.eject(client.Answer(code=1, lines=["OK one"]), "was not removed")
        self.assertFalse([line for line in self.said if "sticks removed" in line])

    def test_an_update_is_said_in_the_corner_until_it_is_over(self) -> None:
        done: list[int | None] = [40]
        self.patch((update.device, "updating", lambda: done[0]), (update, "EVERY", 0.05))

        running: asyncio.Task[None]

        async def screen(kiosk: state.Kiosk) -> None:
            nonlocal running
            running = asyncio.create_task(update.watch(kiosk))
            await asyncio.wait([running])

        async def person() -> None:
            await self.see("Software update")
            await self.shot("update")
            done[0] = None
            await self.until(lambda: not [w for w in self.shown() if isinstance(w, Gtk.ProgressBar)])
            running.cancel()

        self.go(screen, person())

    def test_an_update_that_starts_later_is_said_as_its_file_appears(self) -> None:
        done: list[int | None] = [None]
        looked: list[int] = []
        updating = lambda: noted(looked, 1, done[0])
        self.patch((update.device, "updating", updating), (device, "UPDATE", self.folder / "progress"))

        running: asyncio.Task[None]

        async def screen(kiosk: state.Kiosk) -> None:
            nonlocal running
            watching = work._watch_files(kiosk)
            running = asyncio.create_task(update.watch(kiosk))
            await asyncio.wait([running])
            del watching

        async def person() -> None:
            await self.until(lambda: looked)  # it has seen there is none, and waits for the file
            done[0] = 10
            device.UPDATE.write_text("10 0.5.0\n")
            await self.see("Software update")
            running.cancel()

        self.go(screen, person())

    # what Enter does, and a small screen

    def test_enter_after_a_session_never_switches_the_device_off(self) -> None:
        off = mock.AsyncMock()
        self.patch((power, "off", off))

        async def enter(words: str) -> None:
            await self.see(words, Gtk.Button)
            await self.until(lambda: isinstance(self.kiosk.display.windows[0].get_focus(), Gtk.Button))
            self.kiosk.display.windows[0].activate_focus()  # Enter: the button that has the keys

        for asked, words in (("_over", "Connect"), ("_elsewhere", "Back to sign-in")):
            with self.subTest(asked):
                screen = lambda kiosk, asked=asked: getattr(signin.SignInScreen(kiosk), asked)(Who("frank", "pw"))
                self.assertEqual(self.go(screen, enter(words)), signin.After.SIGN_IN)
                off.assert_not_awaited()

    def test_the_settings_fit_a_screen_of_1024x768(self) -> None:
        small = Gdk.Rectangle()
        small.width, small.height = 1024, 768
        self.patch(
            (Display, "monitors", staticmethod(lambda: [small])),
            (sys.modules[ScreensRoom.__module__], "CONNECTED", [Monitor("DP-1", True, (0, 0), 1024)]),
        )

        async def person() -> None:
            await self.see("Save", Gtk.Button)
            card = self.kiosk.display.pages[-1].card
            across, down = self.kiosk.display.size
            self.assertLessEqual(card.get_preferred_width()[0], across)
            self.assertLessEqual(card.get_preferred_height()[0], down)
            await self.press("Close")

        self.go(settings.show, person())


if __name__ == "__main__":
    unittest.main()
