"""What stands beside the sign-in screen: badge readers, notices, switching off, the first start."""

import asyncio
import fcntl
import shutil
import unittest
from types import SimpleNamespace
from typing import Any
from unittest import mock

import fakes
import places
from otr import asking, client, device, events, files, hardware, paths, tasks
from otr.kiosk import firststart, notice, power
from otr.texts import Texts
from recorder import noted


class Kiosk(unittest.IsolatedAsyncioTestCase):
    """With a kiosk that has no screen: what is asked and said."""

    def setUp(self) -> None:
        self.run_folder = places.folder_of(self)
        self.said: list[str] = []
        self.done: list[str] = []
        self.kiosk: Any = SimpleNamespace(
            settings=fakes.layers(UPDATE_FROM="github"),
            say=Texts("en"),
            closed=set(),
            busy=False,
            device="thin01",
            screens=mock.Mock(ask=mock.AsyncMock(return_value="workgroup"), busy=mock.MagicMock()),
            save=mock.AsyncMock(return_value=client.Answer()),
            reload=mock.AsyncMock(),
            display=mock.MagicMock(),
        )
        self.work: list[Any] = []
        fakes.patch_all(
            self,
            (
                *places.under(
                    self.run_folder,
                    paths,
                    NOTICE="notice",
                    NEWER="newer",
                    UPDATE_ASKED="asked",
                    UPDATE_ANSWER="answer",
                    POWER_ASKED="power",
                ),
                (events, "event", self.said.append),
                (device, "UPDATE", self.run_folder / "progress"),
                (device, "APPLYING", self.run_folder / "applying"),
                (paths, "KIOSK_RUN", self.run_folder),
                (power, "STOPPING", 0),
                (tasks, "alone", self.work.append),
                (client, "request", self.request),
                (firststart, "TESTED", self.run_folder / "selftest.md"),
                (firststart.central, "managed", lambda: False),
            ),
        )

    async def test_a_wifi_card_no_driver_runs_is_named(self) -> None:
        """Not one with its interface, nor one with that of the bus core under it, nor another kind of card."""
        sys = self.run_folder / "sys"
        for address, kind, below in (
            ("0000:00:1f.6", "0x020000", ""),
            ("0000:01:00.0", "0x028000", "net/wlp1s0"),
            ("0000:02:00.0", "0x028000", "bcma0:1/net/wlan0"),
            ("0000:03:00.0", "0x028000", ""),
        ):
            folder = sys / "bus/pci/devices" / address
            (folder / below).mkdir(parents=True)
            for name, value in (("class", kind), ("vendor", "0x8086"), ("device", f"0x{address[5:7]}40")):
                (folder / name).write_text(f"{value}\n")
        with mock.patch.object(hardware, "SYS", sys):
            for said, name in (("", "8086:0340"), ("03:00.0 Network controller: Intel BE201\n", "Intel BE201")):
                with mock.patch.object(firststart.shell, "answer", mock.AsyncMock(return_value=said)):
                    self.assertEqual(await firststart._unbound_card(), name)
            shutil.rmtree(sys / "bus/pci/devices/0000:03:00.0")
            self.assertEqual(await firststart._unbound_card(), "")

    async def request(self, operation: str, **_: object) -> client.Answer:
        self.done.append(operation)
        return client.Answer()

    def test_an_update_runs_as_long_as_its_program_holds_the_lock(self) -> None:
        self.assertIsNone(device.updating())
        device.UPDATE.write_text("40 0.5.0\n")
        self.assertIsNone(device.updating())  # left behind by one that was cut
        with device.UPDATE.open("a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            self.assertEqual(device.updating(), 40)

    async def test_switching_off_waits_for_the_update(self) -> None:
        device.UPDATE.write_text("40 0.5.0\n")
        update = device.UPDATE.open("a")
        fcntl.flock(update, fcntl.LOCK_EX)
        off = asyncio.create_task(power.off(self.kiosk, "Shut down button"))
        await asyncio.sleep(0.2)
        self.assertEqual((self.done, paths.POWER_ASKED.read_text()), ([], "poweroff\n"))
        self.assertTrue(self.kiosk.busy)
        update.close()
        await off
        self.assertEqual(self.done, ["power.off"])
        self.assertFalse(paths.POWER_ASKED.exists())  # not left for the next update

    async def test_a_switch_off_the_device_refuses_is_said(self) -> None:
        with mock.patch.object(client, "request", mock.AsyncMock(return_value=client.Answer(code=1))):
            for restart in (False, True):
                with self.subTest(restart=restart):
                    self.kiosk.screens.ask.reset_mock()
                    await power.off(self.kiosk, "Shut down button", restart=restart)
                    message = self.kiosk.screens.ask.await_args.args[0]
                    self.assertEqual(message.icon, "error")
                    self.assertTrue(self.kiosk.screens.ask.await_args.kwargs["seconds"])  # not for ever
                    self.assertFalse(self.kiosk.busy)

    def test_an_update_is_waited_for_as_long_by_everybody(self) -> None:
        with (
            mock.patch.object(device, "updating", lambda: 40),
            mock.patch.object(device, "UPDATE_MOST", 0),
            mock.patch.object(asking.time, "sleep") as sleep,
            mock.patch.object(asking.shell, "succeeds"),
            self.assertRaises(SystemExit),
        ):
            asking.switch_off()
        self.assertEqual(sleep.call_count, 1)

    async def test_a_kind_of_setup_not_saved_is_not_said_chosen(self) -> None:
        self.kiosk.settings = fakes.layers(LANGUAGE="en")
        self.kiosk.save.return_value = client.Answer(code=1)
        with mock.patch.object(firststart.central, "setup_kind", lambda _: ""):
            await self.start()
        self.assertFalse([line for line in self.said if "kind of setup chosen" in line])

    async def test_a_security_notice_can_start_the_update(self) -> None:
        paths.NOTICE.write_text("id=n1\ntext=Fixes a = b\nurl=https://example.test\nmanaged=no\n")
        band = notice.band(self.kiosk)
        assert band
        self.assertEqual(
            (band.text, [b.name for b in band.buttons]), ("Fixes a = b\nhttps://example.test", ["later", "update"])
        )
        band.pressed("update")
        self.assertIsNone(notice.band(self.kiosk))  # it does not come back
        waiting = asyncio.create_task(self.work[0])
        await asyncio.sleep(0)
        paths.UPDATE_ANSWER.write_text("ERROR no room\n")
        await waiting
        self.assertEqual(paths.UPDATE_ASKED.read_text(), "n1\n")
        self.assertIn("ERROR no room", self.kiosk.screens.ask.await_args.args[0].text)

    def test_a_newer_version_is_said(self) -> None:
        paths.NEWER.write_text("version=9.9\nsecurity_missing=yes\n")
        band = notice.band(self.kiosk)
        assert band
        self.assertIn("9.9 of OpenThinRDP is out, with security fixes", band.text)
        paths.NEWER.write_text("version=$(reboot)\n")
        self.assertIsNone(notice.band(self.kiosk))

    async def start(self, *, online: str = "") -> list[str]:
        """The screens of the first start, in their order."""
        opened: list[str] = []

        def page(name: str, answer: object = None) -> mock.AsyncMock:
            return mock.AsyncMock(side_effect=lambda _: noted(opened, name, answer))

        with (
            mock.patch.object(firststart.region, "choose", page("region", ("it", "it"))),
            mock.patch.object(firststart.wifi, "show", page("wifi")),
            mock.patch.object(firststart.settings_page, "show", page("settings")),
            mock.patch.object(firststart, "NETWORK_SOON", 0),
            mock.patch.object(firststart.connect, "lacking", mock.AsyncMock(return_value=online)),
        ):
            await firststart.run(self.kiosk)
        for work in self.work:
            work.close()
        return opened

    async def test_a_new_device_is_asked_everything_once(self) -> None:
        self.assertEqual(await self.start(), ["region", "settings"])
        self.assertEqual(
            [call.kwargs for call in self.kiosk.save.await_args_list],
            [{"LANGUAGE": "it", "KEYBOARD": ""}, {"SETUP": "workgroup"}],
        )
        self.assertEqual(len(self.work), 1)  # the hardware test

    async def test_a_device_with_a_broker_is_asked_nothing(self) -> None:
        self.kiosk.settings = fakes.layers(BROKER="pc.example.test")
        files.write(firststart.TESTED, "done")
        self.assertEqual((await self.start(online="none"), self.work), ([], []))


if __name__ == "__main__":
    unittest.main()
