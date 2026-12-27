"""A Wi-Fi network joined from the page: every command of the adapter, every step said, every way it can end."""

import contextlib
import io
import stat
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from otr.net import ports, wifi, wifi_adapter, wifi_page
from recorder import Commands, settings


class Room(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.ran = Commands()
        self.events: list[str] = []
        self.slept: list[float] = []
        self.checked: list[str] = []
        self.switched = True
        self.addresses: list[str] = []
        self.renewed: list[str] = []
        self.patch(
            (wifi_adapter, "run", self.ran),
            (wifi_adapter, "switched", lambda: self.switched),
            (wifi_adapter, "address", lambda _: self.addresses.pop(0) if self.addresses else ""),
            (wifi_adapter, "renew", self.renewed.append),
            (wifi_adapter.time, "sleep", self.slept.append),
            (wifi_adapter.events, "event", self.events.append),
            (wifi_adapter.shell, "checked", lambda done: self.checked.append(done.args)),
        )

    def patch(self, *replaced: tuple[object, str, object]) -> None:
        fakes.patch_all(self, replaced)


class Adapter(Room):
    def test_stopped_and_started(self) -> None:
        for on in (True, False):
            wifi_adapter.radio("wlan0", on)
        unit = "openthinrdp-wifi@wlan0.service"
        self.assertEqual(self.ran.lines, [f"systemctl restart {unit}", f"systemctl stop {unit}"])
        self.assertEqual(self.checked, self.ran.lines)
        self.switched = False
        self.ran.lines.clear()
        for on in (True, False):
            wifi_adapter.radio("wlan0", on)
        self.assertEqual(
            self.ran.lines,
            [
                "systemd-run --scope --quiet --collect ifup wlan0",
                "timeout -s KILL 20 ifdown --force wlan0",
                "pkill -f wpa_supplicant.*-i *wlan0( |$)",
            ],
        )

    def test_the_address_waited_for(self) -> None:
        self.addresses = ["a/24"]
        self.assertEqual(wifi_adapter.routable("wlan0", 3), "a/24")
        wait = f"{wifi_adapter.WAIT_ONLINE} --interface=wlan0:routable --ipv4 --timeout=3"
        self.assertEqual(self.ran.lines, [wait])
        self.switched = False
        self.addresses = ["", "", "b/24", "b/24"]
        self.assertEqual((wifi_adapter.routable("wlan0", 3), self.slept), ("b/24", [0.5, 0.5]))
        self.slept.clear()
        self.assertEqual((wifi_adapter.routable("wlan0", 3), len(self.slept)), ("", 6))

    def test_the_search_of_networks(self) -> None:
        heard = "BSS 00:11:22:33:44:55(on wlan0)\n\tsignal: -40.00 dBm\n\tSSID: a\n"
        heard += "BSS 00:11:22:33:44:66(on wlan0)\n\tsignal: -40.50 dBm\n\tcapability: ESS Privacy\n\tSSID: a\n"
        heard += "BSS 00:11:22:33:44:77(on wlan0)\n\tSSID: b\n\tRSN:\t x\n"
        self.assertEqual(wifi_adapter.parse_scan(heard), [(-40, "open", "a"), (-100, "psk", "b")])
        self.ran.answers["iw dev wlan0 scan"] = (0, heard)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(wifi_adapter.scan("wlan0"), 0)
        self.assertEqual(out.getvalue(), "-40\topen\ta\n-100\tpsk\tb\n")
        self.assertEqual(self.ran.lines, ["ip link set wlan0 up", "iw dev wlan0 scan"])
        self.ran.answers["iw dev wlan0 scan"] = (1, "")
        self.assertEqual((wifi_adapter.scan("wlan0"), self.slept), (3, [1] * 5))
        self.assertIn("failed 5 times", self.events[-1])

    def tried(self, log: str = "", status: str = "", code: int = 0, country: str = "IT") -> str:
        self.seen: dict[str, Any] = {}

        def supplicant(line: str) -> None:
            if not line.startswith("wpa_supplicant"):
                return
            room = Path(line.split(" -c ")[1].split("/conf ")[0])
            self.seen.update(room=room, conf=(room / "conf").read_text())
            self.seen["mode"] = stat.S_IMODE((room / "conf").stat().st_mode)
            (room / "log").write_text(log)
            (room / "pid").write_text("77\n")

        self.ran.lines.clear()
        self.slept.clear()
        self.ran.also = supplicant
        self.ran.answers = {"wpa_supplicant": (code, "no driver"), "wpa_cli": (0, status)}
        return wifi_adapter.try_key("wlan0", "net", "ab" * 32, country)

    def test_a_password_tried_with_a_supplicant_of_its_own(self) -> None:
        self.assertEqual(self.tried(status="wpa_state=COMPLETED"), "ok")
        room = self.seen["room"]
        self.assertEqual(self.seen["mode"], 0o600)
        self.assertEqual(
            self.seen["conf"],
            f"ctrl_interface={room}/ctrl\ncountry=IT\nnetwork={{\n\tssid={b'net'.hex()}\n\tscan_ssid=1\n"
            f"\tpsk={'ab' * 32}\n}}\n",
        )
        start = f"wpa_supplicant -B -i wlan0 -D nl80211,wext -c {room}/conf -f {room}/log -P {room}/pid"
        self.assertEqual(self.ran.lines, [start, f"wpa_cli -p {room}/ctrl -i wlan0 status", "kill 77"])
        self.assertEqual(self.slept, [0.5, 0.5])
        self.assertFalse(room.exists())
        self.tried(status="wpa_state=COMPLETED", country="")
        self.assertNotIn("country", self.seen["conf"])

    def test_why_it_did_not_join(self) -> None:
        missing = "CTRL-EVENT-NETWORK-NOT-FOUND\n"
        for log, said, waits in (
            ("WRONG_KEY", "wrongkey", 2),
            ("pre-shared key may be incorrect", "wrongkey", 2),
            ("4-Way Handshake failed", "wrongkey", 2),
            (missing * 3, "notfound", 2),
            (missing * 2, "timeout", 51),
            ("", "timeout", 51),
        ):
            with self.subTest(log=log):
                self.assertEqual((self.tried(log), len(self.slept)), (said, waits))
        self.assertEqual(self.tried(code=1), "timeout")
        self.assertEqual(self.events[-1], "Wi-Fi: wpa_supplicant could not be started: no driver")

    def prefer(self, listed: str, links: list[str], status: int = 0) -> str:
        answers = iter(links)
        said = [""]
        self.ran.lines.clear()
        self.slept.clear()

        def answer(line: str) -> None:
            if line == "iw dev wlan0 link":
                said[0] = next(answers, said[0])
                self.ran.answers["iw dev"] = (0, said[0])

        self.ran.also = answer
        cli = "wpa_cli -p /run/wpa_supplicant -i wlan0"
        self.ran.answers = {f"{cli} status": (status, ""), f"{cli} list_networks": (0, listed)}
        self.patch((wifi_adapter, "routable", lambda nic, seconds: f"{nic} {seconds}"))
        return wifi_adapter.prefer("wlan0", "net")

    def test_the_network_chosen_is_preferred(self) -> None:
        listed = "network id / ssid\n0\tother\tany\n1\tnet\tany\n"
        self.assertEqual(self.prefer(listed, ["\tSSID: net\n"]), "")
        self.assertEqual(self.prefer("header\n5\n", ["x"]), "")  # not listed
        self.assertEqual(self.prefer(listed, ["SSID: other", "SSID: other", "SSID: net"]), "wlan0 20")
        cli = "wpa_cli -p /run/wpa_supplicant -i wlan0"
        link = "iw dev wlan0 link"
        self.assertEqual(
            self.ran.lines,
            [f"{cli} status", f"{cli} list_networks", link, f"{cli} select_network 1", link, link]
            + [f"{cli} enable_network all", "ip -4 addr flush dev wlan0 scope global"],
        )
        self.assertEqual((self.renewed, self.slept), (["wlan0"], [0.5]))
        self.prefer(listed, ["SSID: other"])
        self.assertEqual(self.slept, [0.5] * 30)
        self.prefer(listed, ["SSID: net"], status=1)
        self.assertEqual(self.slept, [0.5] * 20)


class Page(Room):
    def setUp(self) -> None:
        super().setUp()
        self.values: dict[str, str] = {}
        self.radios: list[bool] = []
        self.saved: list[tuple[dict[str, str], bool, int]] = []
        self.out = io.StringIO()
        self.refuse: list[str] = []
        self.result, self.found, self.preferred = "ok", ["192.0.2.9/24"], ""
        self.names: list[str] = []
        self.kept = True
        self.central: dict[str, str] = {}
        self.mine = True
        self.nics = ["wlan0"]
        self.patch(
            (wifi_page, "run", self.ran),
            (wifi_page, "radio", lambda _, on: self.radios.append(on)),
            (wifi_page, "try_key", lambda *a: self.result),
            (wifi_page, "routable", lambda _, seconds: self.found.pop(0) if self.found else ""),
            (wifi_page, "prefer", lambda *_: self.preferred),
            (wifi_page, "add", lambda *_: self.kept),
            (wifi_page, "forget_known", lambda _: self.kept),
            (wifi_page, "update", lambda keys, force: force),
            (wifi_page, "known", lambda: [1, 2]),
            (wifi_page, "known_names", lambda: self.names),
            (wifi_page, "wireless", lambda: self.nics),
            (wifi_page, "LOCK", self.room / "lock"),
            (wifi_page.save, "save", self.save),
            (wifi_page.conf, "Layers", lambda: settings(self.values)),
            (wifi_page.conf, "for_words", lambda: settings(self.values)),
            (wifi_page.central, "copies", lambda: self.central),
            (wifi_page.pin, "check", lambda typed, _: mock.Mock(value="BAD" if typed == "0000" else "")),
            (wifi_page.events, "event", self.events.append),
            (wifi_page.time, "sleep", self.slept.append),
            (wifi_page.texts, "Texts", lambda _: mock.Mock(say=lambda *a: " ".join(a))),
        )

    def save(self, given: dict[str, str], device: object, **more: object) -> tuple[bool, list[str]]:
        self.saved.append((given, bool(more["only_check"]), more["wait"]))
        assert more["heal"]
        return not self.refuse, self.refuse

    def join(self, ssid: str = "net", psk: str = "password1", pin: str = "") -> str:
        del self.radios[:], self.saved[:], self.events[:]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            try:
                return wifi_page.join("wlan0", ssid, psk, pin, mock.Mock())
            except wifi_page.Ended as ended:
                return str(ended)
            finally:
                self.steps = out.getvalue().split()[1::2]

    def test_the_main_network_saved_and_started(self) -> None:
        self.assertEqual(self.join(pin="1234"), "ok 192.0.2.9")
        given = {"WIFI": "on", "WIFI_SSID": "net", "WIFI_SECURITY": "psk", "WIFI_PSK": "password1"}
        given["SETTINGS_PIN"] = "1234"
        self.assertEqual(self.saved, [(given, True, 15), (given, False, 15)])
        self.assertEqual(self.steps, ["stop", "test", "save", "dhcp"])
        self.assertEqual((self.radios, self.ran.lines), ([False], ["ip link set wlan0 up"]))
        self.assertEqual(self.events, ["Wi-Fi from the page: connected to net, 192.0.2.9/24"])

    def test_already_on_it_is_started_again_and_waited_for_twice(self) -> None:
        self.values = {"WIFI": "on", "WIFI_SSID": "net"}
        self.found = ["", "192.0.2.8/24"]
        self.assertEqual(self.join(), "ok 192.0.2.8")
        self.assertEqual(self.radios, [False, True, False, True])
        self.assertNotIn("SETTINGS_PIN", self.saved[0][0])
        self.found = []
        self.assertEqual(self.join(), "noip")
        self.assertEqual(self.events, ["Wi-Fi from the page: joined net, no address from the network"])
        self.preferred = "192.0.2.7/24"
        self.assertEqual(self.join(), "ok 192.0.2.7")

    def test_one_of_the_other_networks_of_the_settings(self) -> None:
        self.values = {"WIFI": "on", "WIFI_SSID": "main", "WIFI_SSID_2": "net"}
        self.join()
        self.assertEqual(self.saved[0][0], {"WIFI_PSK_2": "password1"})
        self.values = {"WIFI": "off", "WIFI_SSID_2": "net"}
        self.join()
        self.assertEqual(self.saved[0][0]["WIFI_SSID"], "net")

    def test_with_no_main_network_yet_this_one_is(self) -> None:
        self.values = {"WIFI": "on"}
        self.assertEqual(self.join(), "ok 192.0.2.9")
        self.assertEqual(self.saved[0][0]["WIFI_SSID"], "net")

    def test_one_more_network_of_the_device(self) -> None:
        self.values = {"WIFI": "on", "WIFI_SSID": "main"}
        self.assertEqual(self.join(), "added 192.0.2.9")
        self.assertEqual((self.saved, self.radios), ([], [False, True]))
        added = "Wi-Fi from the page: net added to the networks of this device (2 of 10)"
        self.assertEqual(self.events[0], added)
        self.kept = False
        self.assertEqual(self.join(), f"saveerror BAD_WRITE {wifi.OWN.plain}")
        self.assertEqual(self.radios, [False, True])

    def test_what_stops_it(self) -> None:
        for ssid, psk in (("", "password1"), ("x" * 33, "password1"), ("net", "short")):
            self.assertEqual((self.join(ssid, psk), self.radios), ("invalid", []), ssid)
        for ssid in ("x", "x" * 32):
            self.assertTrue(self.join(ssid).startswith("ok") or self.join(ssid) == "noip")
        self.refuse = ["not this", "nor that"]
        self.assertEqual((self.join(), self.radios), ("saveerror not this", []))
        self.assertIn("the settings would be refused: not this", self.events[0])
        self.refuse, self.result, self.values = [], "wrongkey", {"WIFI": "on", "WIFI_SSID": "net"}
        self.assertEqual((self.join(), self.radios), ("wrongkey", [False, True]))
        self.assertIn("net not joined (wrongkey)", self.events[0])
        self.values = {}
        self.assertEqual((self.join(), self.radios), ("wrongkey", [False]))

    def test_refused_by_the_save_itself(self) -> None:
        self.patch((wifi_page.save, "save", lambda g, d, **m: (m["only_check"], ["late"])))
        self.assertEqual((self.join(), self.steps), ("saveerror late", ["stop", "test", "save"]))

    def test_another_network_set_in_the_folder(self) -> None:
        self.central = {"a": "WIFI_SSID=corp\n", "b": "X=1\n"}
        self.assertEqual(self.join(), "ok 192.0.2.9 central")
        self.found = []
        self.assertEqual(self.join(), "noip central")
        self.found = ["1.1.1.1/8"]
        self.assertEqual(self.join("corp"), "ok 1.1.1.1")
        self.values, self.found = {"WIFI": "on", "WIFI_SSID": "main"}, ["1.1.1.1/8"]
        self.assertEqual(self.join(), "added 1.1.1.1")

    def main(self, typed: str, *arguments: str) -> tuple[int, str]:
        with (
            mock.patch.object(wifi_page.sent, "typed", return_value=typed),
            mock.patch.object(wifi_page, "Device", return_value=mock.Mock(from_kiosk=True)),
            mock.patch.object(wifi_page, "started_by_kiosk", return_value=True),
            mock.patch.object(wifi_page, "join", lambda *a: f"ok {a[:4]}"),
            mock.patch.object(wifi_page.signal, "signal") as caught,
            mock.patch.object(wifi_page.sys, "stdin") as read,
            mock.patch.object(wifi_page.sys, "stdout", io.StringIO()) as out,
            mock.patch.object(wifi_page.sys, "stderr", io.StringIO()),
        ):
            out.reconfigure = lambda **how: self.encodings.append(how["errors"])
            code = wifi_page.main(list(arguments))
        self.encodings.append(read.reconfigure.call_args.kwargs["errors"])
        self.caught = caught.call_args[0]
        return code, out.getvalue()

    def test_the_commands_of_the_page(self) -> None:
        self.encodings: list[str] = []
        self.assertEqual(self.main("net\npw\n", "connect"), (0, "result ok ('wlan0', 'net', 'pw', '')\n"))
        self.assertEqual(self.encodings, [wifi_page.files.ERRORS] * 2)
        signum, handler = self.caught
        self.assertEqual(signum, wifi_page.signal.SIGTERM)
        with self.assertRaises(SystemExit) as left:
            handler()
        self.assertEqual(left.exception.code, 1)
        self.assertEqual(self.main("net\npw\n0000\n", "connect"), (0, "result pin\n"))
        self.nics = []
        self.assertEqual(self.main("net\npw\n", "connect"), (0, "result nowifi\n"))
        self.assertEqual(self.main("", "scan"), (2, ""))
        self.nics = ["wl9"]
        with mock.patch.object(wifi_page, "scan", lambda nic: nic):
            self.assertEqual(self.main("", "scan"), ("wl9", ""))
        with wifi_page.files.locked(self.room / "lock", 0):
            self.assertEqual(self.main("net\npw\n", "connect"), (0, "result busy\n"))
        self.assertEqual(self.main("", "x"), (2, ""))

    def test_forget(self) -> None:
        self.encodings = []
        self.assertEqual(self.main("net\n", "forget"), (0, "result notpersonal\n"))
        self.names = ["net"]
        self.assertEqual(self.main("net\n", "forget"), (0, "result forgotten\n"))
        self.assertEqual((self.slept, self.events), ([2], ["Wi-Fi from the page: net forgotten"]))
        self.assertEqual(self.main("net\n0000\n", "forget"), (0, "result pin\n"))
        self.kept = False
        self.assertEqual(self.main("net\n", "forget")[1], f"result saveerror BAD_WRITE {wifi.OWN.plain}\n")
        self.kept = True
        self.patch((wifi_page, "update", lambda *_, **__: False))
        self.assertIn("saveerror", self.main("net\n", "forget")[1])

    def test_known(self) -> None:
        self.encodings = []
        self.values = {"WIFI": "on", "WIFI_SSID": "a", "WIFI_SSID_2": "b"}
        self.names = ["c"]
        self.assertEqual(self.main("", "known"), (0, "main\ta\nextra\tb\npersonal\tc\n"))
        self.values["WIFI"] = "off"
        self.assertEqual(wifi_page.listed(), [("extra", "b"), ("personal", "c")])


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
        hexed = lambda name: name.encode().hex()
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
                mock.patch.object(wifi, "wireless", lambda: []),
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
