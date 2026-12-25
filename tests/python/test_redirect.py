"""Which USB devices go to Windows whole, and how FreeRDP is told."""

import asyncio
import unittest
from unittest import mock

from fakes import Device
from otr import conf, redirect
from otr.redirect import UsbDevice, goes_whole, usb_ids, usb_option


def device(*interfaces: str, **more: object) -> UsbDevice:
    """ "03/01" = a keyboard."""
    pairs = tuple((i.partition("/")[0], i.partition("/")[2]) for i in interfaces)
    return UsbDevice("1-1", "abcd:0001", interfaces=pairs, **more)  # type: ignore[arg-type]


class Rule(Device):
    def test_what_goes_whole(self) -> None:
        cases = (
            (device("ff"), False, True),
            (device("03/00"), False, True),
            (device("03/01"), False, False),
            (device("03/02"), False, False),
            (device("0b"), False, False),
            (device("01", "03/00"), False, False),
            (device("0e"), False, False),
            (device("e0"), False, False),
            (device("08"), False, True),
            (device("08"), True, False),
            (device("08", "ff"), True, True),
            (device("ff", network=True), False, False),
            (device("ff", touch=True), False, False),
            (device("ff", product="Hub Controller"), False, False),
        )
        for thing, auto, whole in cases:
            with self.subTest(thing, auto=auto):
                self.assertEqual(goes_whole(thing, auto=auto), whole)

    def test_listed_and_local(self) -> None:
        plugged = [
            device("ff"),
            UsbDevice("1-2", "abcd:0002", interfaces=(("0b", ""),)),
            UsbDevice("1-3", "abcd:0003", interfaces=(("08", ""),), system=True),
        ]
        cases = (
            ("auto", set(), set(), ["abcd:0001"]),
            ("auto", {"abcd:0002", "abcd:0003", "ffff:0001"}, set(), ["abcd:0001", "ffff:0001"]),
            ("all", set(), {"abcd:0001"}, []),
            ("disks", set(), set(), []),
            ("list", {"abcd:0001", "nonsense"}, set(), ["abcd:0001"]),
        )
        for mode, listed, local, ids in cases:
            with self.subTest(mode, listed=listed, local=local):
                self.assertEqual(usb_ids(plugged, mode, listed, local), ids)

    def test_the_option(self) -> None:
        cases = (
            (["a:1", "b:2"], "list", "/usb:id:a:1#b:2,delay:15"),
            ([], "list", ""),
            (["a:1"], "auto", "/usb:auto,id:a:1,filter:03#09#0b#e0#01#0e#08,delay:15"),
            ([], "all", "/usb:auto,filter:03#09#0b#e0#01#0e,delay:15"),
        )
        for ids, mode, option in cases:
            with self.subTest(mode, ids=ids):
                self.assertEqual(usb_option(ids, mode), option)


class Sysfs(Device):
    def plug(self, port: str, ids: str, *interfaces: tuple[str, str], **files: str) -> None:
        folder = self.folder / "sys/bus/usb/devices" / port
        folder.mkdir(parents=True)
        vendor, product = ids.split(":")
        for name, value in {"idVendor": vendor, "idProduct": product, "busnum": "1", "devnum": "4", **files}.items():
            (folder / name).write_text(f"{value}\n")
        for number, (kind, driver) in enumerate(interfaces):
            interface = folder / f"{port}:1.{number}"
            interface.mkdir()
            (interface / "bInterfaceClass").write_text(f"{kind}\n")
            (interface / "bInterfaceNumber").write_text(f"{number:02x}\n")
            if driver:
                (self.folder / driver).mkdir(exist_ok=True)
                (interface / "driver").symlink_to(self.folder / driver)

    def test_read_and_gathered(self) -> None:
        self.plug("1-1", "ABCD:0001", ("ff", ""), product="Scale")
        self.plug("1-2", "abcd:0002", ("0e", "uvcvideo"), ("01", "snd-usb-audio"))
        self.plug("1-3", "abcd:0003", ("09", ""), bDeviceClass="09")
        self.settings(USB_MODE="auto")
        (self.folder / "dev/ttyUSB0").write_text("")
        (self.folder / "touch-usb").write_text("ABCD:0009\n")
        got = asyncio.run(redirect.gather(conf.Layers(), set()))
        self.assertEqual(
            got,
            redirect.Devices(
                "/usb:auto,id:abcd:0001,filter:03#09#0b#e0#01#0e#08,delay:15",
                (str(self.folder / "dev/ttyUSB0"),),
                True,
            ),
        )
        self.assertEqual(redirect.webcams(), "1-2 abcd:0002")

    def test_a_webcam_taken_whole_is_given_back_once(self) -> None:
        self.plug("1-1", "abcd:0002", ("0e", ""), product="Cam")
        done: set[str] = set()
        self.patch(redirect, "_attach", lambda node, interfaces: "" if interfaces == (0,) else "wrong")
        self.patch(redirect.asyncio, "sleep", mock.AsyncMock())
        self.assertEqual([asyncio.run(redirect.reclaim(redirect.read_usb(), done)) for _ in range(2)], [True, False])
        self.assertIn("USB: Cam (abcd:0002) given back to the thin client", self.events())


if __name__ == "__main__":
    unittest.main()
