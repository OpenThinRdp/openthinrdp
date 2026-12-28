"""What stands beside the sign-in screen: badge readers, notices, switching off, the first start."""

import ast
import asyncio
import ctypes
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

import fakes
from kiosk_parts_room import calls, keys
from otr import device
from otr.kiosk import badge, browser, diagnostics, network, offer, xserver
from otr.signin import people
from otr.texts import Texts


class Badges(unittest.TestCase):
    def test_what_a_reader_types(self) -> None:
        typed: list[str] = []
        self.assertEqual(list(badge.numbers(typed, keys(2, 3, 4) + b"cut")), [])
        self.assertEqual(list(badge.numbers(typed, keys(82, 30, 28))), ["1230a"])  # 0 of the keypad, a letter, Enter
        self.assertEqual(
            list(badge.numbers(typed, keys(2, 28, 2, 3, 4, 5, 96))), ["1234"]
        )  # a stray key, then a number
        self.assertEqual(typed, [])
        self.assertEqual([len(n) for n in badge.numbers(typed, keys(*[2] * 90, 28))], [badge.LONGEST])

    def test_which_devices_are_readers(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "id").mkdir()
            for name, ids, reader in (
                ("Sycreader RFID Technology", "", True),
                ("USB Keyboard with ID card", "", False),
                ("Logitech K120", "", False),
                ("Logitech K120", "046d:c31c", True),
                ("Sycreader RFID Technology", "1234:5678", False),
            ):
                for file, text in (("name", name), ("id/vendor", "046d"), ("id/product", "c31c")):
                    (Path(folder) / file).write_text(f"{text}\n")
                with self.subTest(name=name, ids=ids):
                    self.assertIs(badge.is_reader(Path(folder), set(ids.split())), reader)


class Taken(unittest.IsolatedAsyncioTestCase):
    def _takes(self, folder: Path, system: SimpleNamespace, refused: bool) -> None:
        grab = mock.Mock(ioctl=mock.Mock(side_effect=OSError() if refused else None))
        readers = badge.Readers("", asyncio.Queue())
        with (
            mock.patch.object(badge, "INPUT", folder),
            mock.patch.object(badge, "os", system),
            mock.patch.object(badge, "fcntl", grab),
            mock.patch.object(asyncio.get_running_loop(), "add_reader"),
        ):
            self.assertIs(readers._take(), not refused)
        grab.ioctl.assert_called_once_with(99, badge.GRAB, 1)
        self.assertEqual(list(readers.taken.values()), [] if refused else [99])

    async def test_a_reader_is_taken_for_the_kiosk_alone_or_left(self) -> None:
        """Not taken in the exclusive way, the number of a badge would be typed into the programs of the session."""
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "event3/device").mkdir(parents=True)
            (Path(folder) / "event3/device/name").write_text("RFID Reader\n")
            system = SimpleNamespace(open=lambda *_: 99, close=mock.Mock(), O_RDONLY=0, O_NONBLOCK=0)
            for refused in (False, True):
                with self.subTest(refused=refused):
                    self._takes(Path(folder), system, refused)
            system.close.assert_called_once_with(99)


class Tried(unittest.IsolatedAsyncioTestCase):
    """The computers of the diagnostics."""

    async def test_each_on_its_own_port_and_all_at_once(self) -> None:
        tried: list[int] = []
        all_there = asyncio.Event()

        async def state(_: str, port: int, __: float) -> str:
            tried.append(port)
            if len(tried) == 3:
                all_there.set()
            await all_there.wait()
            return "open"

        kiosk: Any = SimpleNamespace(
            say=Texts("en"),
            settings=fakes.layers(RDP_GATEWAY="192.0.2.1:8443", BROKER="192.0.2.2 192.0.2.3:3390", VPN="off"),
        )
        with mock.patch.object(diagnostics.ports, "state", state), mock.patch.object(device, "freerdp", lambda: "3"):
            async with asyncio.timeout(5):
                lines = await diagnostics._remote(kiosk)
            self.assertEqual(sorted(tried), [3389, 3390, 8443])
            self.assertIn("port 8443", lines[0])
            kiosk.settings = fakes.layers(RDP_GATEWAY="192.0.2.1", VPN="off")
            all_there.set()
            await diagnostics._remote(kiosk)
        self.assertEqual(tried[-1], 443)


def _reads(function: ast.AsyncFunctionDef, call: ast.Call) -> bool:
    """The code of the answer of CALL is read in FUNCTION, or the answer is passed on."""
    body = ast.unparse(function)
    names = [
        node.targets[0].id
        for node in ast.walk(function)
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Await) and node.value.value is call
        if isinstance(node.targets[0], ast.Name)
    ]
    passed = any(f"{n}.code" in body or f"return {n}\n" in f"{body}\n" for n in names)
    return passed or f"(await {ast.unparse(call)}).code" in body


class Guards(unittest.TestCase):
    def test_what_otrd_answers_is_looked_at(self) -> None:
        """What could not be done is a code, not an empty answer: it is read, passed on, or a comment "no code:" at the
        call says why not."""
        unread = []
        for file, tree, call in calls("client.request"):
            lines = file.read_text(encoding="utf-8").split("\n")
            function = next(f for f in ast.walk(tree) if isinstance(f, ast.AsyncFunctionDef) and call in ast.walk(f))
            if not _reads(function, call) and "no code:" not in "\n".join(lines[call.lineno - 2 : call.end_lineno]):
                unread.append(f"{file.name}:{call.lineno}")
        self.assertEqual(unread, [])

    def test_a_browser_opens_only_as_the_settings_say(self) -> None:
        how = [ast.unparse(call.args[2]) for _, _, call in calls("browser.show")]
        self.assertEqual(set(how) - {"kiosk.settings.get('WEB_BUTTON')", "'kiosk'"}, set())
        self.assertTrue(how)


class XKey(unittest.TestCase):
    def test_it_is_good_whatever_the_name_of_the_device(self) -> None:
        # X may start before a new device has its name: a key for the old one would leave the screen black
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(Path, "home", lambda: Path(folder)):
            file = Path(folder) / "Xauthority"
            xserver.key(file)
            # as the programs of X look for it: by the name of the device (family 256) and the number of the screen
            find = ctypes.CDLL("libXau.so.6").XauGetBestAuthByAddr
            find.restype = ctypes.c_void_p
            kinds, lengths = (ctypes.c_char_p * 1)(xserver.COOKIE), (ctypes.c_int * 1)(len(xserver.COOKIE))
            for name in (b"openthinrdp", b"otr-1a2b3c"):
                with self.subTest(name), mock.patch.dict(os.environ, XAUTHORITY=str(file)):
                    self.assertIsNotNone(find(256, len(name), name, 1, b"0", 1, kinds, lengths))


class Browser(unittest.TestCase):
    def test_the_scale_and_the_page(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder)
            for scale, option, pixels in ((1.5, ["--force-device-scale-factor=1.5"], '"1.5"'), (1.0, [], '"-1.0"')):
                with self.subTest(scale):
                    self.assertEqual([o for o in browser._chromium(profile, scale, "app") if "scale" in o], option)
                    self.assertNotIn("--kiosk", browser._firefox(profile, scale, kiosk=False))
                    self.assertIn(pixels, (profile / "user.js").read_text())
            self.assertIn("--kiosk", browser._chromium(profile, 1.0, "kiosk"))

    def test_after_a_power_off_it_does_not_ask_to_restore_the_pages(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            kept = Path(folder) / "Default/Preferences"
            kept.parent.mkdir()
            kept.write_text('{"exit_type":"Crashed","exited_cleanly":false,"other":1}')
            browser._chromium(Path(folder), 1.0, "kiosk")
            self.assertEqual(kept.read_text(), '{"exit_type":"Normal","exited_cleanly":true,"other":1}')


class Authorities(unittest.IsolatedAsyncioTestCase):
    async def test_a_renewed_one_takes_the_place_of_the_old_and_a_removed_one_goes(self) -> None:
        names: list[str] = []

        async def certutil(*command: str) -> str:
            if "-A" in command:
                names.append(command[command.index("-n") + 1])
            if "-D" in command:
                names.remove(command[command.index("-n") + 1])
            return "Certificate Nickname   Trust Attributes\n\n" + "".join(
                f"{name}   C,,  \n" for name in [*names, "of the user"]
            )

        with tempfile.TemporaryDirectory() as folder:
            database, authority = Path(folder) / "nssdb", Path(folder) / "ca/company.crt"
            authority.parent.mkdir()
            with (
                mock.patch.object(browser.shell, "answer", certutil),
                mock.patch.object(browser.paths, "ETC", Path(folder)),
            ):
                await browser._trust(database)
                self.assertFalse(database.exists())  # nothing to trust: no database made
                authority.write_text("the first")
                await browser._trust(database)
                (database / "cert9.db").touch()
                first = list(names)
                await browser._trust(database)
                self.assertEqual((len(first), names), (1, first))
                authority.write_text("the renewed one")
                await browser._trust(database)
                self.assertEqual((len(names), names == first), (1, False))
                authority.unlink()
                await browser._trust(database)
                self.assertEqual(names, [])


class Network(unittest.TestCase):
    def test_a_wifi_name_that_is_not_ascii_is_read_as_the_wifi_page_reads_it(self) -> None:
        nic = mock.Mock(wired=[], wifi=["wlan0"])
        said = "Connected to 00:11:22:33:44:55\n\tSSID: Caff\\xc3\\xa8\n\tsignal: -50 dBm\n"
        with (
            mock.patch.object(network.hardware, "network", lambda: nic),
            mock.patch.object(network.shell, "output", lambda *_, **__: said),
            mock.patch.object(network.net, "ip", lambda _: "192.0.2.9"),
        ):
            self.assertEqual(network.link().name, "Caff\u00e8")


class Enrolled(unittest.TestCase):
    def test_only_a_person_in_place_asks_for_a_pin(self) -> None:
        kiosk: Any = SimpleNamespace(settings=fakes.layers(SIGNIN="pin", SIGNIN_DESKTOP="personal"))
        tpm = mock.Mock(is_char_device=lambda: True)
        kept = Path(self.enterContext(tempfile.TemporaryDirectory()))
        licensed = mock.patch.object(offer.licensing, "until", lambda: date.max)
        with licensed, mock.patch.object(offer, "TPM", tpm), mock.patch.object(people, "PEOPLE", kept):
            for name, way in (("a.new", offer.Way.PASSWORD), ("a.old", offer.Way.PASSWORD), ("a", offer.Way.PIN)):
                with self.subTest(name):
                    (kept / name).mkdir()
                    (kept / name / "user").write_text("frank\n")
                    self.assertIs(offer.way(kiosk), way)


if __name__ == "__main__":
    unittest.main()
