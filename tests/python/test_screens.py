"""The screens beside the sign-in on a real screen (Xvfb): pressed and read as a person does, their answers checked.
otrd is a stand-in.

With OTR_SHOTS=folder each screen is also photographed there.
"""

import errno
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from gi.events import GLibEventLoopPolicy
from gi.repository import Gtk
from otr import client, conf, paths, texts
from otr.kiosk import work
from otr.kiosk.monitors import Monitors
from otr.kiosk.screens import (
    fields,
    settings,
)
from otr.kiosk.screens import widgets as widgets_of_the_kiosk
from otr.settings import schema
from recorder import stand_in
from screens_room import CONNECTED, SETTINGS, ScreensRoom


class SettingsPage(ScreensRoom):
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
        self.assertEqual(stand_in(self.fields("settings.save")["settings"])["BROKER"], "pc.example.test")
        stand_in(settings.connect.diagnose).assert_awaited_with("pc.example.test")

    def test_the_keyboard_follows_the_language_until_chosen(self) -> None:
        async def person() -> None:
            await self.press("Management")
            (await self.field("Language")).set_active_id("it")
            await self.press("Save")

        self.go(settings.show, person())
        self.assertEqual(self.fields("settings.save")["settings"], {"LANGUAGE": "it", "KEYBOARD": "us"})


if __name__ == "__main__":
    unittest.main()
