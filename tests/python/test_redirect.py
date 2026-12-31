"""Which USB devices go to Windows whole, and how FreeRDP is told."""

import asyncio
import errno
import struct
import unittest
from typing import Any
from unittest import mock

from fakes import Device
from otr import conf, redirect
from otr.redirect import UsbDevice, goes_whole, kept_ids, usb_ids, usb_option
from recorder import noted


def device(*interfaces: str, **more: object) -> UsbDevice:
    """ "03/01" = a keyboard."""
    pairs = tuple((i.partition("/")[0], i.partition("/")[2]) for i in interfaces)
    return UsbDevice("1-1", "abcd:0001", interfaces=pairs, **more)  # type: ignore[arg-type]  # the fields a test gives


class Rule(Device):
    def test_what_goes_whole(self) -> None:
        cases: tuple[tuple[Any, ...], ...] = (
            (device("ff"), False, True),
            (device("03/00"), False, True),
            (device("03/01"), False, False),
            (device("03/02"), False, False),
            (device("0b"), False, False),
            (device("09"), False, False),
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
        cases: tuple[tuple[Any, ...], ...] = (
            ("auto", set(), set(), ["abcd:0001"]),
            ("auto", {"abcd:0002", "abcd:0003", "ffff:0001"}, set(), ["abcd:0001", "ffff:0001"]),
            ("all", set(), {"abcd:0001"}, []),
            ("disks", set(), set(), []),
            ("list", set(), set(), []),
            ("list", {"abcd:0001", "nonsense"}, set(), ["abcd:0001"]),
        )
        for mode, listed, local, ids in cases:
            with self.subTest(mode, listed=listed, local=local):
                kept = kept_ids(plugged, listed, local, set())
                self.assertEqual(usb_ids(plugged, mode, listed, kept), ids)

    def test_what_never_goes_to_windows_also_plugged_in_later(self) -> None:
        plugged = [
            UsbDevice("1-1", "aaaa:0001", interfaces=(("0b", ""),)),
            UsbDevice("1-2", "aaaa:0002", system=True),
            UsbDevice("1-3", "aaaa:0003", network=True),
            UsbDevice("1-4", "aaaa:0004", product="Hub Controller"),
            UsbDevice("1-5", "aaaa:0005", touch=True),
            UsbDevice("1-6", "aaaa:0006", interfaces=(("ff", ""),)),
        ]
        always = {"aaaa:0001", "aaaa:0002", "bbbb:0001"}
        own = {"aaaa:0003", "aaaa:0004", "aaaa:0005", "cccc:0001"}
        for named, kept in ((set(), always | own), (always | own, always)):
            with self.subTest(named=bool(named)):
                self.assertEqual(kept_ids(plugged, named, {"bbbb:0001", "no id"}, {"cccc:0001"}), kept)

    def test_the_option(self) -> None:
        classes = "filter:03#09#0b#e0#01#0e"
        cases: tuple[tuple[Any, ...], ...] = (
            (["a:1", "b:2"], "list", {"c:3"}, "/usb:id:a:1#b:2,delay:15"),
            ([], "list", set(), ""),
            (["a:1"], "auto", set(), f"/usb:auto,id:a:1,{classes}#08,delay:15"),
            ([], "disks", set(), f"/usb:auto,{classes}#08,delay:15"),
            ([], "all", set(), f"/usb:auto,{classes},delay:15"),
            (["a:1"], "all", {"d:4", "c:3"}, f"/usb:auto,id:a:1,not:c:3#d:4,{classes},delay:15"),
        )
        for ids, mode, kept, option in cases:
            with self.subTest(mode, ids=ids):
                self.assertEqual(usb_option(ids, mode, kept), option)


class Sysfs(Device):
    def setUp(self) -> None:
        super().setUp()
        self.patch(redirect.disks.shell, "output", lambda *_: '{"blockdevices": []}')

    def tty(self, name: str, port: str) -> None:
        """A serial port of the device on the USB port PORT."""
        (self.folder / "dev" / name).write_text("")
        if port:
            node = self.folder / "sys/class/tty" / name
            node.mkdir(parents=True)
            (node / "device").symlink_to(self.folder / "sys/bus/usb/devices" / port / f"{port}:1.0")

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
        self.tty("ttyUSB0", "")
        (self.folder / "touch-usb").write_text("ABCD:0009\n")
        got = asyncio.run(redirect.gather(conf.Layers(), set()))
        self.assertEqual(
            got,
            redirect.Devices(
                "/usb:auto,id:abcd:0001,not:abcd:0009,filter:03#09#0b#e0#01#0e#08,delay:15",
                (str(self.folder / "dev/ttyUSB0"),),
                True,
            ),
        )
        # pcscd installed and listening (a reader plugged in once): the next connection has the readers
        (self.folder / "run/pcscd.comm").touch()
        self.assertTrue(asyncio.run(redirect.gather(conf.Layers(), set())).smartcard)

    def test_a_serial_adapter_is_a_com_port_or_goes_whole_never_both(self) -> None:
        self.plug("1-1", "abcd:0001", ("ff", ""))
        self.plug("1-2", "abcd:0002", ("02", ""))
        for name, port in (("ttyUSB0", "1-1"), ("ttyACM0", "1-2"), ("ttyS0", "")):
            self.tty(name, port)
        usb, acm, built_in = (str(self.folder / "dev" / name) for name in ("ttyUSB0", "ttyACM0", "ttyS0"))
        for settings, ports in (
            ({"USB_MODE": "all"}, (built_in,)),
            ({"USB_MODE": "disks"}, (usb, acm, built_in)),
            ({"USB_MODE": "all", "USB_LOCAL": "abcd:0002"}, (acm, built_in)),
        ):
            with self.subTest(settings):
                self.settings(**settings)
                self.assertEqual(asyncio.run(redirect.gather(conf.Layers(), set())).serial, ports)
        (self.folder / "sys/class/tty/console").mkdir()
        (self.folder / "sys/class/tty/console/active").write_text("ttyS0 tty1\n")
        self.assertEqual(redirect.serial_ports([]), (usb, acm))  # the console of the device stays its own

    def test_what_is_read_of_a_device(self) -> None:
        self.plug("1-1", "abcd:0001", ("03", ""), ("01", "snd-usb-audio"), ("0e", "usbfs"))
        folder = self.folder / "sys/bus/usb/devices/1-1"
        (folder / "1-1:1.0/bInterfaceProtocol").write_text("01\n")
        (folder / "1-1:1.2/bInterfaceNumber").write_text("0a\n")
        (folder / "devnum").write_text("\n")
        (got,) = redirect.read_usb()
        self.assertEqual(got.interfaces, (("03", "01"), ("01", ""), ("0e", "")))
        self.assertEqual((got.unbound, got.node, got.network, got.system), ((10,), "", False, False))
        (folder / "devnum").write_text("12\n")
        self.assertEqual(redirect.read_usb()[0].node, str(self.folder / "dev/bus/usb/001/012"))

    def test_the_touch_screens_the_kernel_marks_as_direct(self) -> None:
        for number, (ident, properties) in enumerate((("abcd:0001", "2"), ("abcd:0002", "1"), ("abcd:0003", "x"))):
            self.plug(f"1-{number + 1}", ident)
            entry = self.folder / f"sys/class/input/input{number}"
            entry.mkdir(parents=True)
            (entry / "properties").write_text(f"{properties}\n")
            (entry / "device").symlink_to(self.folder / f"sys/bus/usb/devices/1-{number + 1}")
        self.assertEqual(redirect.touch_ids(), {"abcd:0001"})

    def test_a_webcam_taken_whole_is_given_back_once(self) -> None:
        self.plug("1-1", "abcd:0002", ("0e", ""), product="Cam")
        done: set[str] = set()
        self.patch(redirect, "_attach", lambda node, interfaces: "" if interfaces == (0,) else "wrong")
        self.patch(redirect.asyncio, "sleep", mock.AsyncMock())
        self.assertEqual([asyncio.run(redirect.reclaim(redirect.read_usb(), done)) for _ in range(2)], [True, False])
        self.assertIn("USB: Cam (abcd:0002) given back to the thin client", self.events())

    def test_two_webcams_of_one_model_are_both_given_back(self) -> None:
        for port, number in (("1-1", 4), ("1-2", 5)):
            self.plug(port, "abcd:0002", ("0e", ""), product="Cam")
            (self.folder / "sys/bus/usb/devices" / port / "devnum").write_text(f"{number}\n")
        attached: list[str] = []
        self.patch(redirect, "_attach", lambda node, _: noted(attached, node, ""))
        self.patch(redirect.asyncio, "sleep", mock.AsyncMock())
        asyncio.run(redirect.reclaim(redirect.read_usb(), set()))
        self.assertEqual(len(set(attached)), 2)

    def _asked_to_attach(self, refused: OSError | None, given: bool, said: str) -> None:
        request = 0xC0005512 | struct.calcsize("iiP") << 16  # USBDEVFS_IOCTL
        sleep = mock.AsyncMock()
        with (
            mock.patch.object(redirect.fcntl, "ioctl", side_effect=refused) as ioctl,
            mock.patch.object(redirect.asyncio, "sleep", sleep),
        ):
            self.assertEqual(asyncio.run(redirect.reclaim(redirect.read_usb(), set())), given)
            asked = [(call.args[1], struct.unpack("iiP", call.args[2])) for call in ioctl.call_args_list]
            numbers = (0, 1) if given else (0,)
            self.assertEqual(asked, [(request, (number, 0x5517, 0)) for number in numbers])
            self.assertEqual([call.args for call in sleep.await_args_list], [(2,)] if given else [])
            self.assertIn(said, self.events().splitlines()[-1])

    def test_the_kernel_is_asked_to_attach_each_interface(self) -> None:
        self.plug("1-1", "abcd:0002", ("0e", ""), ("01", ""), product="Cam")
        node = self.folder / "dev/bus/usb/001/004"
        node.parent.mkdir(parents=True)
        node.write_text("")
        for refused, given, said in (
            (None, True, "given back"),
            (OSError(errno.EBUSY, "busy"), True, "given back"),
            (OSError(errno.ENODEV, "gone"), False, "not given back: interface 0: ENODEV"),
        ):
            with self.subTest(refused):
                self._asked_to_attach(refused, given, said)
        node.unlink()
        node.mkdir()
        self.assertFalse(asyncio.run(redirect.reclaim(redirect.read_usb(), set())))
        self.assertIn("not given back: open: EISDIR", self.events())

    def test_the_devices_are_read_again_once_given_back(self) -> None:
        self.plug("1-1", "abcd:0002", ("0e", ""))
        read = mock.Mock(side_effect=redirect.read_usb)
        self.patch(redirect, "read_usb", read)
        self.patch(redirect, "_attach", lambda *_: "")
        self.patch(redirect.asyncio, "sleep", mock.AsyncMock())
        asyncio.run(redirect.gather(conf.Layers(), set()))
        self.assertEqual(read.call_count, 2)


class Sound(unittest.TestCase):
    def test_the_speaker_and_the_microphone_in_use(self) -> None:
        said = {"@DEFAULT_AUDIO_SINK@": ' * node.description = "Desk speaker"\n', "@DEFAULT_AUDIO_SOURCE@": ""}

        async def answer(*command: str, **_: object) -> str:
            return said[command[-1]]

        with mock.patch.object(redirect.shell, "answer", answer):
            self.assertEqual(asyncio.run(redirect.sound()), "speaker Desk speaker, microphone none")


if __name__ == "__main__":
    unittest.main()
