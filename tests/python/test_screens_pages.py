"""The screens beside the sign-in on a real screen (Xvfb): pressed and read as a person does, their answers checked.
otrd is a stand-in.

With OTR_SHOTS=folder each screen is also photographed there.
"""

import asyncio
import time
import unittest
from unittest import mock

from gi.events import GLibEventLoopPolicy
from otr import client, connect, paths, texts
from otr.kiosk import offer, state
from otr.kiosk.screens import (
    corners,
    region,
    text,
)
from otr.session import waits
from screens_room import ScreensRoom


class Pages(ScreensRoom):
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
                    return str(column.get_children()[1].get_text())

                self.assertEqual(GLibEventLoopPolicy().get_event_loop().run_until_complete(look()), date)


if __name__ == "__main__":
    unittest.main()
