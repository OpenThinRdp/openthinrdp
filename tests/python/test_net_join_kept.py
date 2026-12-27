"""A Wi-Fi network joined from the page: every command of the adapter, every step said, every way it can end."""

import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from otr.net import ports, wifi
from recorder import Commands, settings


class Kept(unittest.TestCase):
    def test_the_list_of_the_device(self) -> None:
        secret = mock.Mock(**{"read.return_value": "", "unreadable.return_value": False})
        with mock.patch.object(wifi, "OWN", secret):
            self.assertTrue(wifi.forget_known("x"))
            secret.forget.assert_called_once_with()
            wifi.add("x", "k")
        secret.keep.assert_called_once_with(f"{b'x'.hex()}\tk\n")

    def test_update_tells_the_supplicant(self) -> None:
        ran = Commands()
        secret = mock.Mock(**{"read.return_value": None, "unreadable.return_value": False, "keep.return_value": True})
        own = mock.Mock(**{"read.return_value": None, "unreadable.return_value": False})
        values = {"WIFI_SSID": "n", "WIFI_COUNTRY": "IT"}
        with (
            mock.patch.object(wifi, "WIFI", secret),
            mock.patch.object(wifi, "OWN", own),
            mock.patch.object(wifi, "run", ran),
            mock.patch.object(wifi, "wireless", lambda: ["wl0"]),
            mock.patch.object(wifi, "LOCK", Path(tempfile.gettempdir()) / "otr-wifi-test.lock"),
            mock.patch.object(wifi.conf, "Layers", lambda: settings(values)),
        ):
            self.assertTrue(wifi.update({"": "ab" * 32}))
            self.assertIn("\ncountry=IT\n", secret.keep.call_args[0][0])
            self.assertEqual(ran.lines, ["wpa_cli -p /run/wpa_supplicant -i wl0 reconfigure"])
            secret.keep.return_value = False
            self.assertFalse(wifi.update({"": "cd" * 32}))
            values.pop("WIFI_COUNTRY")
            secret.keep.return_value = True
            secret.unreadable.return_value = True
            self.assertFalse(wifi.update({}, force=True))


class Blocks(unittest.TestCase):
    def blocks(self, values: dict[str, str], own: list[tuple[str, str]], saved: str = "") -> tuple[list[str], bool]:
        device = mock.Mock(wifi_key=lambda name: saved if name != "nokey" else "")
        with (
            mock.patch.object(wifi.eap, "missing", lambda *_: ""),
            mock.patch.object(wifi.eap, "block", lambda _, mode: [f"eap={mode}"]),
        ):
            found, missing = wifi.configuration(settings(values), {}, device, own)
        return [block[0].removeprefix("ssid=") for block in found], missing

    def test_each_network_once(self) -> None:
        hexed: Callable[[str], str] = lambda name: name.encode().hex()
        own = [(hexed("a"), "k"), (hexed("b"), "k"), (hexed("b"), "k2")]
        found = self.blocks({"WIFI_SSID": "a", "WIFI_SSID_2": "c", "WIFI_SSID_3": "c"}, own, "key")
        self.assertEqual(found, ([hexed("a"), hexed("c"), hexed("b")], False))
        self.assertEqual(self.blocks({}, []), ([], False))
        self.assertEqual(self.blocks({"WIFI_SSID": "a"}, [], ""), ([], True))
        for security in ("peap", "tls"):
            values = {"WIFI_SSID": "a", "WIFI_SECURITY": security}
            self.assertEqual(self.blocks(values, []), ([hexed("a")], False), security)

    def test_one_added_or_forgotten_leaves_the_others(self) -> None:
        a, b = (name.encode().hex() for name in "ab")
        key = "0" * 64
        kept = f"{a}\t{key}\n{b}\t{key}\n"
        secret = mock.Mock(**{"read.return_value": kept, "unreadable.return_value": False})
        with mock.patch.object(wifi, "OWN", secret):
            wifi.add("b", "1" * 64)
            self.assertEqual(secret.keep.call_args[0][0], f"{b}\t{'1' * 64}\n{a}\t{key}\n")
            wifi.forget_known("a")
            self.assertEqual(secret.keep.call_args[0][0], f"{b}\t{key}\n")

    def test_what_stops_the_writing(self) -> None:
        secret = mock.Mock(**{"read.return_value": None, "unreadable.return_value": True, "keep.return_value": True})
        own = mock.Mock(**{"read.return_value": None, "unreadable.return_value": False})
        for security, own_key in (("psk", ""), ("peap", "_2"), ("tls", "_2")):
            values = {"WIFI_SSID": "n", "WIFI_SSID_2": "m", "WIFI_SECURITY": security}
            keys = {"": "ab" * 32, "_2": "ab" * 32} if not own_key else {own_key: "ab" * 32}
            with (
                mock.patch.object(wifi, "WIFI", secret),
                mock.patch.object(wifi, "OWN", own),
                mock.patch.object(wifi, "wireless", list),
                mock.patch.object(wifi, "Device", lambda: mock.Mock(wifi_key=lambda _: "")),
                mock.patch.object(wifi.eap, "missing", lambda *_: ""),
                mock.patch.object(wifi.eap, "block", lambda *_: []),
                mock.patch.object(wifi.conf, "Layers", lambda values=values: settings(values)),
            ):
                # the file that cannot be read now is written over only when every key of it was typed
                self.assertTrue(wifi._update(keys, force=True), security)
                self.assertFalse(wifi._update({}, force=True), security)


class Ports(unittest.TestCase):
    def test_who_answers(self) -> None:
        for error, said in ((ConnectionRefusedError, "refused"), (OSError, "silent"), (UnicodeError, "silent")):
            with mock.patch.object(ports.socket, "create_connection", side_effect=error):
                self.assertEqual(ports.knock("h", 1, 1), said)

    def test_the_computers_around(self) -> None:
        knocked: list[tuple[str, int, float]] = []

        def knock(address: str, port: int, seconds: float) -> str:
            knocked.append((address, port, seconds))
            return "open" if address in ("10.0.0.1", "10.0.0.254") else "refused"

        with mock.patch.object(ports, "knock", knock), mock.patch.object(ports, "_named", str):
            self.assertEqual(ports.scan("10.0.0.9"), ["10.0.0.1", "10.0.0.254"])
        self.assertEqual((len(knocked), knocked[0][1:]), (253, (3389, 1)))
        self.assertNotIn("10.0.0.9", [k[0] for k in knocked])


if __name__ == "__main__":
    unittest.main()
