"""The screens beside the sign-in on a real screen (Xvfb): pressed and read as a person does, their answers checked.
otrd is a stand-in.

With OTR_SHOTS=folder each screen is also photographed there.
"""

import asyncio
import errno
import os
import subprocess
import sys
import tempfile
import time
import unittest
from collections.abc import Callable, Coroutine
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

import fakes
from fakes import Uevents
from gi.events import GLibEventLoopPolicy
from gi.repository import Gdk, Gtk
from otr import client, conf, connect, device, events, hardware, net, paths, shell, texts, uevents, x11
from otr.freerdp import Who
from otr.kiosk import browser, firststart, offer, power, signin, state, work
from otr.kiosk.monitors import Monitor, Monitors
from otr.kiosk.screens import (
    ask,
    bluetooth,
    corners,
    display,
    fields,
    monitors,
    region,
    settings,
    text,
    update,
    usb_corner,
    wifi,
)
from otr.kiosk.screens import pin as pin_screen
from otr.kiosk.screens import widgets as widgets_of_the_kiosk
from otr.kiosk.screens.display import Display
from otr.session import waits
from otr.session.person import Button, Message
from otr.settings import pin, schema
from otr.settings.schema import Setting

SETTINGS = {
    "LANGUAGE": "en",
    "BROKER": "rdbroker.example.test",
    "SETUP": "domain",
    "BG_TOP": "#1b2733",
    "BG_BOTTOM": "#000000",
    "NETMODE": "dhcp",
    "TRANSPORT": "auto",
    "SCREENS_BUTTON": "on",
    "CLOCK": "24",
    "WIFI": "on",
    "KEYBOARD": "",
}
CONNECTED = [Monitor("DP-1", True, (0, 0), 640), Monitor("DP-2", False, (640, 0), 640)]
UNKNOWN: set[str] = set()


def widgets(top: Gtk.Widget) -> list[Gtk.Widget]:
    found: list[Gtk.Widget] = [top]
    if isinstance(top, Gtk.Container):
        top.forall(lambda child: found.extend(widgets(child)))
    return found


class Screens(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        (self.folder / "class/net/wlan0").mkdir(parents=True)
        self.values = dict(SETTINGS)
        self.asked: list[tuple[str, dict[str, object]]] = []
        self.answers: dict[str, client.Answer] = {}
        self.said: list[str] = []
        self.held: dict[str, asyncio.Event] = {}  # operations otrd has not ended yet
        said = texts.Texts.show

        def show(these: texts.Texts, key: str, *values: str) -> str:
            if (
                key not in these.texts
                and not key.startswith(("F_", "SEC_", "H_", "Help_"))
                and key != "DHCP"
                and not key.isdigit()
            ):
                UNKNOWN.add(key)
            return said(these, key, *values)

        self.patch(
            (texts.Texts, "show", show),
            (state, "Layers", SimpleNamespace(now=self.layers)),
            (client, "request", self.request),
            (Monitors, "arrange", mock.AsyncMock(return_value=CONNECTED)),
            (state.keyboard, "use", mock.AsyncMock()),
            (paths, "KIOSK_RUN", self.folder),
            (net, "RESOLV", self.folder / "resolv.conf"),
            (net, "SYS", self.folder / "class/net"),
            (pin, "OWN", self.folder / "pin"),
            (pin, "SITE", self.folder / "pin-site"),
            (hardware, "SYS", self.folder),
            (settings, "BLUETOOTH", self.folder),
            (events, "event", self.said.append),
            (shell, "answer", mock.AsyncMock(return_value="")),
            (shell, "output", mock.Mock(return_value="")),
        )

    def patch(self, *changes: tuple[object, str, object]) -> None:
        fakes.patch_all(self, changes)

    def layers(self) -> conf.Layers:
        layers = conf.Layers(())
        layers.layers = [self.values, conf.parse(paths.DEFAULTS.read_text(encoding="utf-8"))]
        return layers

    async def request(self, operation: str, on_line: Any = None, **fields: object) -> client.Answer:
        self.asked.append((operation, fields))
        answer = self.answers.get(operation, client.Answer())
        for line in answer.lines if on_line else []:
            on_line(line)
        await asyncio.sleep(0.05)  # the answer comes later than its lines
        if operation in self.held:
            await self.held[operation].wait()
        if operation == "settings.save" and not answer.code:
            self.values.update(fields["settings"])
        return answer

    def fields(self, operation: str) -> dict[str, object]:
        return next(fields for name, fields in self.asked if name == operation)

    # the person

    def shown(self) -> list[Gtk.Widget]:
        return [w for top in Gtk.Window.list_toplevels() if top.get_mapped() for w in widgets(top) if w.get_mapped()]

    async def see(self, words: str, kind: type = Gtk.Widget) -> Gtk.Widget:
        """The button or the text with these words, once it is on the screen and can be used."""
        async with asyncio.timeout(5):
            while True:
                for widget in self.shown():
                    if (
                        isinstance(widget, (Gtk.Button, Gtk.Label))
                        and isinstance(widget, kind)
                        and words in (widget.get_label() or "")
                        and widget.is_sensitive()
                    ):
                        return widget
                await asyncio.sleep(0.02)

    async def press(self, words: str) -> None:
        """A button with these words, or the section of the settings with this name."""
        async with asyncio.timeout(5):
            while True:
                for widget in self.shown():
                    if (
                        isinstance(widget, (Gtk.Button, Gtk.Label))
                        and words in (widget.get_label() or "")
                        and widget.is_sensitive()
                    ):
                        while widget and not isinstance(widget, (Gtk.Button, Gtk.ListBoxRow)):
                            widget = widget.get_parent()
                        if isinstance(widget, Gtk.Button):
                            return widget.clicked()
                        if widget:
                            return widget.get_parent().select_row(widget)
                await asyncio.sleep(0.02)

    def entries(self) -> list[Gtk.Entry]:
        return [w for w in self.shown() if isinstance(w, Gtk.Entry)]

    async def field(self, title: str) -> Gtk.Widget:
        """The widget beside a title of the settings page."""
        await self.see(title, Gtk.Label)
        label = next(w for w in self.shown() if isinstance(w, Gtk.Label) and w.get_label() == title)
        grid = label.get_parent()
        at = grid.child_get_property(label, "top-attach")
        return next(w for w in grid.get_children() if grid.child_get_property(w, "top-attach") == at and w is not label)

    def photograph(self, name: str) -> None:
        if folder := os.environ.get("OTR_SHOTS"):
            while Gtk.events_pending():
                Gtk.main_iteration()
            screen = Gdk.get_default_root_window()
            Gdk.pixbuf_get_from_window(screen, 0, 0, screen.get_width(), screen.get_height()).savev(
                f"{folder}/{name}.png", "png", [], []
            )

    async def shot(self, name: str) -> None:
        if os.environ.get("OTR_SHOTS"):
            await asyncio.sleep(0.3)  # drawn whole before its picture
            self.photograph(name)

    async def until(self, true: Callable[[], object]) -> None:
        """Looked at until it holds: the limit is for a screen that never gets there."""
        async with asyncio.timeout(5):
            while not true():
                await asyncio.sleep(0.02)

    def go(self, screen: Any, person: Coroutine[Any, Any, None]) -> Any:
        """What the screen SCREEN(kiosk) answers, while the person uses it."""

        async def both() -> Any:
            kept = Monitors()
            kept.connected = CONNECTED
            self.kiosk = state.Kiosk(self.layers(), kept)
            async with asyncio.timeout(30), asyncio.TaskGroup() as tasks:
                shown = tasks.create_task(screen(self.kiosk))
                tasks.create_task(person)
            return shown.result()

        try:
            return GLibEventLoopPolicy().get_event_loop().run_until_complete(both())
        finally:
            self.assertEqual(UNKNOWN, set(), "texts no language has")

    def test_settings_not_read_at_the_start_are_said_on_the_screen_and_tried_again(self) -> None:
        said, seen = texts.Texts("en").show("SETTINGS_UNREAD"), []
        tries = [True, True, False]

        def now() -> conf.Layers:
            if tries.pop(0):
                seen.append(any(isinstance(w, Gtk.Label) and w.get_label() == said for w in self.shown()))
                raise OSError(errno.EIO, "I/O error")
            return self.layers()

        self.patch((work, "Layers", SimpleNamespace(now=now)), (work, "UNREAD_AGAIN", 0.3))
        self.patch((work.conf, "for_words", self.layers))
        kept = Monitors()
        kept.connected = CONNECTED
        read = GLibEventLoopPolicy().get_event_loop().run_until_complete(work.first_settings(kept))
        self.assertEqual((read.get("BROKER"), seen, tries), (SETTINGS["BROKER"], [False, True], []))

    def test_what_a_file_holds_that_is_not_utf_8_is_still_shown(self) -> None:
        # a notice, a last report: read from a file, they reach a label as they are
        self.assertEqual(widgets_of_the_kiosk.label("Caff\udce8", "text").get_text(), "Caff?")
        # WEB_LABEL of a site.conf saved as ANSI by Windows is the text of a button
        self.assertEqual(widgets_of_the_kiosk.button("Caff\udce8", "webbtn", lambda: None).get_label(), "Caff?")

    # the settings

    def test_every_field_of_the_page_is_a_setting(self) -> None:
        read = schema.parse((paths.HOME / "settings.schema").read_text(encoding="utf-8"))
        other = settings.PASSWORDS | {"TS_STATE", "DOT1X_STATE", "SHARE_TEST"}
        named = {item.partition("@")[0].partition("=")[0] for items in read.pages.values() for item in items}
        self.assertEqual(named - set(read.settings) - other, set())

    def test_the_time_zones_are_utc_and_those_of_the_system_in_order(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            table = Path(folder) / "zone1970.tab"
            table.write_text(
                "# code\tcoordinates\tTZ\nIT,SM,VA\t+4154+01229\tEurope/Rome\nCI\t+0519-00402\tAfrica/Abidjan\tnote\n"
            )
            with mock.patch.object(fields, "ZONES", table):
                self.assertEqual(list(fields._zones()), ["Africa/Abidjan", "Europe/Rome", "UTC"])
            with mock.patch.object(fields, "ZONES", table / "missing"):
                self.assertEqual(list(fields._zones()), ["UTC"])

    def test_only_what_was_changed_is_saved_and_a_refusal_keeps_the_page(self) -> None:
        self.answers["settings.save"] = client.Answer(code=1, lines=["- Netmask is not valid."])

        async def person() -> None:
            (await self.field("Broker")).set_text("other.example.test")
            await self.shot("settings")
            await self.press("Save")
            await self.see("Netmask is not valid.")
            await self.shot("settings-refused")
            self.answers["settings.save"] = client.Answer()
            await self.press("Save")

        self.go(settings.show, person())
        self.assertEqual(self.fields("settings.save"), {"settings": {"BROKER": "other.example.test"}, "heal": "yes"})

    def test_a_password_typed_and_the_folder_tried_with_it(self) -> None:
        self.answers["folder.test"] = client.Answer(lines=["trying", "OK: the folder can be read"])

        async def person() -> None:
            await self.press("Management")
            password = await self.field("Management folder password")
            self.assertFalse(password.get_visibility())
            password.emit("icon-press", Gtk.EntryIconPosition.SECONDARY, None)
            self.assertTrue(password.get_visibility())
            password.set_text("secret")
            await self.press("Test")
            await self.see("OK: the folder can be read")
            await self.press("Close")

        self.go(settings.show, person())
        self.assertEqual(
            (self.fields("folder.test")["password"], [n for n, _ in self.asked]), ("secret", ["folder.test"])
        )

    def test_one_pc_hides_what_a_domain_needs_and_its_new_address_is_checked(self) -> None:
        self.values["SETUP"] = "workgroup"

        async def person() -> None:
            combo = await self.field("Remote computer")
            self.assertFalse(
                [w for w in self.shown() if isinstance(w, Gtk.Label) and w.get_label() in ("Domain", "Broker")]
            )
            combo.get_child().set_text("pc.example.test")
            await self.press("Save")
            await self.see("answers")
            await self.press("OK")

        self.values["BROKER"] = ""
        self.patch((settings.connect, "diagnose", mock.AsyncMock(return_value="rdp-answers")))
        self.go(settings.show, person())
        self.assertEqual(self.fields("settings.save")["settings"]["BROKER"], "pc.example.test")
        settings.connect.diagnose.assert_awaited_with("pc.example.test")

    def test_the_keyboard_follows_the_language_until_chosen(self) -> None:
        async def person() -> None:
            await self.press("Management")
            (await self.field("Language")).set_active_id("it")
            await self.press("Save")

        self.go(settings.show, person())
        self.assertEqual(self.fields("settings.save")["settings"], {"LANGUAGE": "it", "KEYBOARD": "us"})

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

    def has_an_address(self) -> None:
        """Got by DHCP: the fields show it, the settings say nothing of it."""
        self.patch(
            (net, "address", lambda nic="": "192.0.2.57/24" if nic else ""),
            (hardware, "route", lambda: ("192.0.2.1", "eth0")),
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

    def test_the_language_of_the_first_start_is_shown_at_once(self) -> None:
        async def person() -> None:
            await self.see("Next")
            (await self.field("Language")).set_active_id("it")
            await self.shot("region")
            await self.press("Avanti")

        self.assertEqual(self.go(region.choose, person()), ("it", "it"))

    def test_diagnostics_are_sent_to_the_administrator(self) -> None:
        async def person() -> None:
            await self.see("Close")
            await self.shot("diagnostics")
            await self.press("Send")
            await self.see("saved on it")
            await self.press("Close")

        self.go(text.show_diagnostics, person())
        self.assertEqual(self.fields("diagnostics.collect"), {"why": "device"})

    def test_the_report_of_the_hardware_is_sent_by_the_device_whatever_the_web_button_is(self) -> None:
        # a name the machine gives of itself may not be UTF-8
        (self.folder / "report.md").write_bytes(b"# Report\n- `FAIL` Wi-Fi \xff\n")
        self.patch((paths, "SELFTEST", self.folder / "report.md"))
        for web, code, words in (
            ("none", 0, "has been sent"),
            ("app", 0, "has been sent"),
            ("kiosk", 0, "has been sent"),
            ("browser", 1, "could not be sent"),
        ):
            with self.subTest(web):
                self.values["WEB_BUTTON"] = web
                self.answers["hardware.send"] = client.Answer(code=code)

                async def person(words: str = words) -> None:
                    await self.press("Send to the OpenThinRDP project")
                    await self.see(words)
                    await self.press("Close")

                self.go(text.check_hardware, person())

    def test_the_report_of_the_hardware_closed_is_not_sent(self) -> None:
        (self.folder / "report.md").write_text("# Report\n")
        self.patch((paths, "SELFTEST", self.folder / "report.md"))

        async def person() -> None:
            await self.press("Close")

        self.go(text.check_hardware, person())
        self.assertNotIn("hardware.send", [operation for operation, *_ in self.asked])

    def test_a_hardware_test_that_left_no_report_is_said(self) -> None:
        self.patch((paths, "SELFTEST", self.folder / "report.md"))

        async def person() -> None:
            await self.see("could not be tested")
            await self.press("Close")

        self.go(text.check_hardware, person())

    def test_a_cable_pulled_during_the_wait_is_said(self) -> None:
        said = texts.Texts("en")
        self.patch((connect, "lacking", mock.AsyncMock(side_effect=["cable", "none", "none", "none", "none"])))

        async def wait(kiosk: state.Kiosk) -> None:
            since = asyncio.get_running_loop().time()
            with self.assertRaises(waits.Cancelled):
                await waits.network_screen(kiosk.screens, kiosk.say, kiosk.settings, since, 60)

        async def person() -> None:
            await self.see(said.show("T_NET").splitlines()[0])
            await self.press("Cancel")

        self.go(wait, person())

    def test_a_name_that_is_not_utf8_is_shown_while_the_work_goes_on(self) -> None:
        async def work_on(kiosk: state.Kiosk) -> None:
            with kiosk.screens.busy("Sign-in", "starting") as busy:
                busy.say("Connecting, broker caf\udce9")
                await self.see("Connecting, broker caf?")

        async def person() -> None:
            pass

        self.go(work_on, person())

    def test_the_kiosk_says_how_long_until_its_page_comes_back(self) -> None:
        self.values.update(WEB_BUTTON="kiosk", KIOSK_URL="https://example.test/")
        made: list[str] = []

        async def look(kiosk: state.Kiosk) -> None:
            for memory in (offer.Memory(page_wait=60), offer.Memory(used=True, page_wait=60), offer.Memory()):
                made.append(offer.of(kiosk, memory).note)

        async def person() -> None:
            pass

        self.go(look, person())
        self.assertIn("After 60 s without activity", made[0])  # the page closed at once
        self.assertIn("After 5 min without activity", made[1])
        self.assertIn("in 5 seconds", made[2])

    def test_the_date_is_in_the_order_of_the_language(self) -> None:
        noon = time.struct_time((2026, 12, 26, 12, 0, 0, 5, 360, 0))
        for language, date in (("en", "Saturday 26 December"), ("zh", "12月26日 星期六")):
            with self.subTest(language), mock.patch.object(corners.time, "localtime", lambda *_: noon):

                async def look(language: str = language) -> str:
                    column = corners.clock(self.layers(), texts.Texts(language))
                    await asyncio.sleep(0.05)
                    return column.get_children()[1].get_text()

                self.assertEqual(GLibEventLoopPolicy().get_event_loop().run_until_complete(look()), date)

    def browser_on_path(self) -> None:
        """A program in the place of Chromium, the only thing not real: it says how it was started and stays until the
        person closes it (the file "close")."""
        program = self.folder / "bin/chromium"
        program.parent.mkdir()
        program.write_text(
            f'#!/bin/sh\necho "$@" >{self.folder}/opened\n'
            f"while [ ! -e {self.folder}/close ]; do sleep 0.05; done\n: >{self.folder}/closed-by-the-person\n"
        )
        program.chmod(0o755)
        environment = {"PATH": f"{program.parent}:{os.environ['PATH']}", "HOME": str(self.folder)}
        started = mock.patch.dict(os.environ, environment)
        started.start()
        self.addCleanup(started.stop)

    def test_a_browser_stays_open_until_the_person_closes_it(self) -> None:
        self.browser_on_path()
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

        async def screen(kiosk: state.Kiosk) -> None:
            nonlocal running
            running = asyncio.create_task(usb_corner.over_session(kiosk))
            await asyncio.wait([running])

        running: asyncio.Task[None]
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

        running: asyncio.Task[None]
        self.go(screen, person())

    def test_an_update_that_starts_later_is_said_as_its_file_appears(self) -> None:
        done: list[int | None] = [None]
        looked: list[int] = []
        updating = lambda: looked.append(1) or done[0]
        self.patch((update.device, "updating", updating), (device, "UPDATE", self.folder / "progress"))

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

        running: asyncio.Task[None]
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
            (sys.modules[__name__], "CONNECTED", [Monitor("DP-1", True, (0, 0), 1024)]),
        )

        async def person() -> None:
            await self.see("Save", Gtk.Button)
            card = self.kiosk.display.pages[-1].card
            across, down = self.kiosk.display.size
            self.assertLessEqual(card.get_preferred_width()[0], across)
            self.assertLessEqual(card.get_preferred_height()[0], down)
            await self.press("Close")

        self.go(settings.show, person())

    # a page left alone

    def left_alone(self, seconds: float = 1000) -> None:
        """Nobody has touched keyboard and mouse for SECONDS; the pages look often."""
        self.idle = seconds
        for owner, name, value in ((x11, "idle", lambda: self.idle), (display, "IDLE_LOOK", 0.02)):
            patcher = mock.patch.object(owner, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def by_itself(self, screen: Any) -> Any:
        """What SCREEN answers when nobody touches anything."""

        async def timed(kiosk: state.Kiosk) -> Any:
            async with asyncio.timeout(3):
                return await screen(kiosk)

        return self.go(timed, asyncio.sleep(0))

    def test_a_page_left_alone_answers_as_esc(self) -> None:
        (self.folder / "pin").write_text("hash")
        self.left_alone()
        self.assertIsNone(self.by_itself(pin_screen.ask))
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
                self.assertIsNone(self.by_itself(screen))
        self.assertEqual([n for n, _ in self.asked if n in ("settings.save", "wifi.connect")], [])

    def test_a_message_with_one_button_left_alone_goes_and_the_help_goes_back(self) -> None:
        self.left_alone()
        said = Message("warn", "Saved", "a note")
        self.assertEqual(self.by_itself(lambda kiosk: kiosk.screens.ask(said, [Button("ok", "OK")])), "")
        self.patch((settings.connect, "diagnose", mock.AsyncMock(return_value="off")))
        self.assertFalse(self.by_itself(lambda kiosk: settings._check(kiosk, "pc.example.test")))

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
        self.left_alone()
        two = [Button("no", "No"), Button("yes", "Yes")]
        asked = lambda kiosk: kiosk.screens.ask(Message("warn", "", "Which?"), two)
        self.assertEqual(self.go(asked, self.stays("Yes")), "yes")
        self.patch((device, "updating", lambda: 40))
        self.go(monitors.show, self.stays("Cancel"))

    def test_the_folder_being_tried_keeps_the_settings_open(self) -> None:
        self.left_alone(0)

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
        self.left_alone()
        self.patch(
            (firststart, "TESTED", self.folder / "selftest.md"),
            (firststart.central, "managed", lambda: False),
            (firststart.connect, "lacking", mock.AsyncMock(return_value="")),
        )
        self.go(firststart.run, self.stays("Close"))

    def test_a_terminal_left_alone_is_closed_and_the_events_say_so(self) -> None:
        self.left_alone(14 * 60)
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
        signin.browser.show.assert_not_awaited()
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
        question = lambda seconds: lambda _: ask.ask("Remote screen", "Allow?", ["No:11", "Yes:0"], 0, seconds)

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
