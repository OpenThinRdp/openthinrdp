"""The screens beside the sign-in on a real screen (Xvfb): pressed and read as a person does, their answers checked.
otrd is a stand-in.

With OTR_SHOTS=folder each screen is also photographed there.
"""

import asyncio
import unittest
from unittest import mock

from gi.repository import Gtk
from otr import client, texts
from otr.kiosk import state
from otr.kiosk.monitors import Monitors
from otr.kiosk.screens import (
    settings,
    wifi,
)
from screens_room import ScreensRoom


class Saving(ScreensRoom):
    def test_the_pin_is_asked_and_sent_with_the_save(self) -> None:
        (self.folder / "pin").write_text("hash")
        self.answers["pin.check"] = client.Answer(lines=["ok"])

        async def person() -> None:
            await self.see("OK", Gtk.Button)
            await self.shot("pin")
            self.entries()[0].set_text("1234")
            await self.press("OK")
            (await self.field("Broker")).set_text("other.example.test")
            await self.press("Save")

        self.go(settings.show, person())
        self.assertEqual(
            self.fields("settings.save")["settings"], {"BROKER": "other.example.test", "SETTINGS_PIN": "1234"}
        )

    def test_a_static_address_starts_from_the_one_the_device_has(self) -> None:
        self.has_an_address()

        async def person() -> None:
            await self.press("Network")
            combo = next(w for w in self.shown() if isinstance(w, Gtk.ComboBoxText) and w.get_active_id() == "dhcp")
            combo.set_active_id("static")
            await self.press("Save")

        self.go(settings.show, person())
        self.assertEqual(
            self.fields("settings.save")["settings"],
            {"NETMODE": "static", "IPADDR": "192.0.2.57", "GATEWAY": "192.0.2.1"},
        )

    def test_save_with_nothing_changed_only_says_saved(self) -> None:
        self.has_an_address()
        del self.values["SETUP"]  # nothing says the kind yet: the page shows the usual one

        async def person() -> None:
            await self.press("Save")
            await self.see("Settings saved")

        self.go(settings.show, person())
        self.assertEqual(self.asked, [])

    def test_what_is_typed_is_still_there_after_the_wifi_page(self) -> None:
        async def person() -> None:
            (await self.field("Broker")).set_text("other.example.test")
            await self.press("Wi-Fi...")
            await self.see("Choose a network in ")
            await self.press("Close")
            self.assertEqual((await self.field("Broker")).get_text(), "other.example.test")
            await self.press("Save")

        self.go(settings.show, person())
        self.assertEqual(self.fields("settings.save"), {"settings": {"BROKER": "other.example.test"}, "heal": "yes"})

    def test_settings_that_change_while_they_are_read_are_read_again(self) -> None:
        async def reload(kiosk: state.Kiosk) -> bool:
            async def arrange(_: object) -> None:
                kiosk.changed.set()

            self.patch((Monitors, "arrange", mock.AsyncMock(side_effect=arrange)))
            await kiosk.reload()
            return kiosk.changed.is_set()

        self.assertTrue(self.go(reload, asyncio.sleep(0)))

    def test_the_time_as_the_settings_want_it(self) -> None:
        self.patch((texts.time, "strftime", lambda form: {"%H:%M": "15:07", "%I:%M %p": "03:07 PM"}[form]))
        for clock, shown in (("24", "15:07"), ("12", "3:07 PM")):
            self.values["CLOCK"] = clock
            self.assertEqual(texts.hour(self.layers()), shown)

    def test_a_wrong_pin_opens_nothing(self) -> None:
        (self.folder / "pin").write_text("hash")
        self.answers["pin.check"] = client.Answer(lines=["wrong"])

        async def person() -> None:
            await self.see("OK", Gtk.Button)
            self.entries()[0].set_text("0000")
            await self.press("OK")
            await self.see("Wrong PIN")

        self.go(settings.show, person())
        self.assertEqual([n for n, _ in self.asked], ["pin.check"])

    def test_a_pin_that_could_not_be_checked_is_not_said_wrong(self) -> None:
        (self.folder / "pin").write_text("hash")
        self.answers["pin.check"] = client.Answer(code=1)

        async def person() -> None:
            await self.see("OK", Gtk.Button)
            self.entries()[0].set_text("1234")
            await self.press("OK")
            await self.see("could not be checked")

        self.go(settings.show, person())

    # the pages

    def test_saved_networks_that_cannot_be_read_are_said(self) -> None:
        self.answers["wifi.scan"] = client.Answer(lines=["-50\tpsk\toffice"])
        self.answers["wifi.known"] = client.Answer(code=1)

        async def person() -> None:
            await self.see("did not answer")
            await self.press("Close")

        self.go(wifi.show, person())


if __name__ == "__main__":
    unittest.main()
