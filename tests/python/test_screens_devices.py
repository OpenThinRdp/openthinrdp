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
from otr.kiosk.monitors import Monitor
from otr.kiosk.screens import (
    bluetooth,
    fields,
    monitors,
    wifi,
)
from otr.settings import schema
from otr.settings.schema import Setting
from screens_room import ScreensRoom


class Devices(ScreensRoom):
    def test_wifi_scans_joins_and_forgets(self) -> None:
        self.answers["wifi.scan"] = client.Answer(lines=["-50\tpsk\toffice", "-80\topen\tcafe"])
        self.answers["wifi.known"] = client.Answer(lines=["personal\thome"])
        self.answers["wifi.connect"] = client.Answer(lines=["step test", "result ok 10.0.0.5"])
        self.answers["wifi.forget"] = client.Answer(lines=["result forgotten"])

        def link() -> wifi.network.Link:
            joined = any(name == "wifi.connect" for name, _ in self.asked)
            return wifi.network.Link("wifi", "office", 4, "10.0.0.5") if joined else wifi.network.Link()

        self.patch((wifi.network, "link", link))

        async def person() -> None:
            await self.pick("office")
            self.entries()[0].set_text("password1")
            await self.press("Connect")
            await self.see("10.0.0.5")
            await self.see("joined now")
            await self.shot("wifi")
            await self.pick("home")
            await self.press("Forget")
            await self.see("home", Gtk.Label)
            await self.until(lambda: any(name == "wifi.forget" for name, _ in self.asked))
            await self.press("Close")

        self.go(wifi.show, person())
        self.assertEqual(self.fields("wifi.connect"), {"name": "office", "key": "password1", "pin": ""})
        self.assertEqual(self.fields("wifi.forget"), {"name": "home", "pin": ""})

    async def pick(self, words: str) -> None:
        widget = await self.see(words)
        while not isinstance(widget, Gtk.ListBoxRow):
            widget = widget.get_parent()
        widget.get_parent().select_row(widget)

    def test_bluetooth_pairs_the_device_chosen(self) -> None:
        self.answers["bluetooth.scan"] = client.Answer(lines=["AA:BB:CC:DD:EE:FF\tHeadset\t0"])

        async def person() -> None:
            self.held["bluetooth.pair"] = asyncio.Event()
            # nothing chosen: the two that act on a device cannot be pressed
            await self.see("Refresh", Gtk.Button)
            acting = [w for w in self.shown() if isinstance(w, Gtk.Button) and w.get_label() in ("Pair", "Remove")]
            self.assertEqual([w.is_sensitive() for w in acting], [False, False])
            await self.pick("Headset")
            await self.shot("bluetooth")
            await self.press("Pair")
            # the card takes no input while otrd works: see() would not count its words
            await self.until(lambda: any(getattr(w, "get_label", str)() == "Pairing..." for w in self.shown()))
            self.held["bluetooth.pair"].set()
            await self.see("Done", Gtk.Label)
            await self.press("Close")

        self.go(lambda kiosk: bluetooth.page(kiosk, "12"), person())
        self.assertEqual(self.fields("bluetooth.pair"), {"mac": "AA:BB:CC:DD:EE:FF", "pin": "12"})

    def test_the_screens_swapped_and_the_main_one_saved(self) -> None:
        async def person() -> None:
            await self.see("⇄")
            await self.shot("monitors")
            await self.press("⇄")
            next(w for w in self.shown() if isinstance(w, Gtk.ComboBoxText)).set_active_id("2")
            await self.press("Save")

        self.go(monitors.show, person())
        self.assertEqual(self.fields("settings.save")["settings"], {"DISPLAY_PRIMARY": "2", "DISPLAY_ORDER": "2,1"})

    def test_any_of_five_monitors_can_be_the_main_one_but_only_four_are_put_in_order(self) -> None:
        five = mock.Mock(connected=[Monitor(f"DP-{n}", n == 1, (n * 100, 0), 100) for n in range(1, 6)])
        five.say = texts.Texts("en")
        primary, order = (fields.choices(five, Setting(f"DISPLAY_{what}", "choice")) for what in ("PRIMARY", "ORDER"))
        assert primary and order
        self.assertEqual(list(primary), ["auto", *"12345"])
        self.assertEqual((len(order), list(order)[-1]), (1 + 24, "4,3,2,1"))

    def test_a_field_opens_on_a_value_its_list_does_not_know_and_shows_what_was_typed(self) -> None:
        async def page(kiosk: state.Kiosk) -> None:
            scale = Setting("DISPLAY_SCALE", "choice")
            for value, typed, first, now in (
                ("110", None, "110", "110"),
                ("", None, "auto", "auto"),
                ("125", "150", "125", "150"),
            ):
                with self.subTest(value=value, typed=typed):
                    made = fields.field(kiosk, scale, value, typed)
                    self.assertEqual((made.first, made.now()), (first, now))

        self.go(page, asyncio.sleep(0))

    def test_a_value_shows_its_name_also_one_the_page_does_not_offer(self) -> None:
        async def page(kiosk: state.Kiosk) -> None:
            vpn = schema.load().settings["VPN"]
            # WireGuard is set up by the manager: not offered here, still said by its name when the device has it
            self.assertEqual(fields.choices(kiosk, vpn), {"off": "Off", "tailscale": "On"})
            made = fields.field(kiosk, vpn, "wireguard")
            self.assertEqual((made.now(), made.widget.get_active_text()), ("wireguard", "WireGuard"))

        self.go(page, asyncio.sleep(0))


if __name__ == "__main__":
    unittest.main()
