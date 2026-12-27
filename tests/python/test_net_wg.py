"""The WireGuard tunnel: its keys, its files of networkd, what is made again and what is left alone."""

import socket
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import fakes
import places
from fakes import layers
from otr import files, secret
from otr.net import wg

SET = {"VPN_SERVER": "vpn.example.test", "VPN_SERVER_KEY": "k", "VPN_ADDRESS": "10.0.0.2/32", "VPN": "wireguard"}


class Tunnel(fakes.Device):
    """networkd, wg and ip are stand-ins that write down what they are asked; "link" exists once networkd made it."""

    def setUp(self) -> None:
        super().setUp()
        self.ran: list[str] = []
        self.said: list[str] = []
        self.dns: list[object] = []
        self.failing: set[str] = set()
        self.made, self.handshake, self.found = "MADE", 0, "192.0.2.5"
        self.installed, self.moved = True, True
        self.owner: list[tuple[str, str]] = []
        self.link = self.folder / "sys/otr-wg"
        for owner, name, value in (
            (secret, "PLAIN", {name: self.folder / name for name in secret.PLAIN}),
            (secret, "SEALED", self.folder / "sealed"),
            (secret, "enabled", lambda: False),
            *places.under(
                self.folder,
                wg,
                SYS="sys",
                NETDEV="network/40.netdev",
                NETWORK="network/40.network",
                STATE="state",
            ),
            (wg, "run", self.run_it),
            (wg, "say", self.said.append),
            (wg, "switched", lambda: self.moved),
            (wg, "dns_on", lambda *args: self.dns.append(args)),
            (wg, "dns_off", lambda: self.dns.append("off")),
            (wg.need, "install", lambda _: self.installed),
            (wg.shutil, "chown", lambda path, group: self.owner.append((path.name, group))),
            (socket, "getaddrinfo", self.resolve),
        ):
            self.patch(owner, name, value)

    def resolve(self, host: str, port: int, **_: object) -> list[tuple[object, ...]]:
        if not self.found:
            raise OSError("no such name")
        return [(socket.AF_INET6, 0, 0, "", ("2001:db8::1", port)), (socket.AF_INET, 0, 0, "", (self.found, port))]

    def run_it(self, *command: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
        said = " ".join(command)
        self.ran.append(said)
        out = {"wg genkey": self.made, "wg pubkey": f"PUB-{(stdin or '').strip()}"}.get(said, "")
        if "latest-handshakes" in said:
            out = f"peer {self.handshake}" if self.handshake >= 0 else ""
        if said.startswith("ip link del") and said not in self.failing:
            self.link.unlink(missing_ok=True)
        return subprocess.CompletedProcess(command, int(said in self.failing), out, "no")

    def start(self, **settings: str) -> None:
        self.ran.clear()
        wg.start(layers(**(SET | settings)))

    def netdev(self) -> str:
        return files.read(wg.NETDEV) or ""

    def key_file(self) -> Path:
        return self.folder / "vpn-wg.key"


class Keys(Tunnel):
    def test_made_once_and_never_replaced(self) -> None:
        self.start()
        self.assertEqual(files.value(self.key_file()), "MADE")
        self.assertIn("public key PUB-MADE", self.events())
        self.assertIn("PrivateKey=MADE\n", self.netdev())
        self.made = "ANOTHER"
        self.start()
        self.assertEqual(wg.public(), "PUB-MADE")
        self.assertNotIn("wg genkey", self.ran)

    def test_without_one_there_is_no_tunnel_and_it_is_said(self) -> None:
        self.assertEqual(wg.public(), "")
        self.made = ""
        self.start()
        self.assertEqual((self.said, self.netdev(), self.events()), (["wireguard: key not made"], "", ""))
        self.made = "MADE"
        self.patch(secret.Secret, "keep", lambda *_: False)
        self.said.clear()
        self.start()
        self.assertEqual((self.said, self.netdev()), (["wireguard: key not made"], ""))

    def test_a_shared_key_that_cannot_be_read_keeps_what_is_up(self) -> None:
        self.patch(secret.Secret, "unreadable", lambda kept: kept.name == "vpn-wg.psk")
        self.start()
        self.assertEqual(self.said, ["wireguard: pre-shared key not readable from the TPM"])
        self.assertEqual(self.netdev(), "")


class Starting(Tunnel):
    def test_what_is_written_for_networkd(self) -> None:
        self.start()
        self.assertIn("Endpoint=192.0.2.5:51820\n", self.netdev())
        self.assertEqual(wg.NETDEV.stat().st_mode & 0o777, 0o640)
        self.assertEqual(self.owner, [("40.netdev", "systemd-network")])
        self.assertTrue(wg.NETWORK.is_file())
        self.assertIn("ip link del otr-wg", self.ran)
        self.assertIn("networkctl reload", self.ran)
        self.assertEqual(self.said, ["wireguard: up"])
        self.assertIn("tunnel to vpn.example.test (192.0.2.5:51820), address 10.0.0.2/32", self.events())
        self.assertEqual(self.dns, [])

    def test_a_device_that_is_as_wanted_is_not_made_again(self) -> None:
        self.start()
        self.link.touch()
        self.start()
        self.assertNotIn("ip link del otr-wg", self.ran)
        self.assertEqual(self.events().count("WireGuard tunnel to"), 1)
        self.start(VPN_SERVER="vpn.example.test:1000")
        self.assertIn("ip link del otr-wg", self.ran)

    def test_a_tunnel_cut_before_its_new_files_is_still_made_again(self) -> None:
        self.start()
        self.link.touch()
        write = files.write

        def cut(path: Path, *more: object) -> None:
            if path == wg.NETDEV:
                raise OSError(5, "cut")
            write(path, *more)  # type: ignore[arg-type]  # the rows of the table, passed on

        with mock.patch.object(files, "write", cut), self.assertRaises(OSError):
            self.start(VPN_SERVER="vpn.example.test:1000")
        self.assertIn("ip link del otr-wg", self.ran)

    def test_without_its_settings_it_says_so_and_takes_the_old_one_down(self) -> None:
        for missing in ("VPN_SERVER", "VPN_SERVER_KEY", "VPN_ADDRESS"):
            with self.subTest(missing):
                self.start()
                self.said.clear()
                self.start(**{missing: ""})
                self.assertEqual(self.said, ["wireguard: VPN_SERVER, VPN_SERVER_KEY and VPN_ADDRESS are needed"])
                self.assertFalse(wg.NETDEV.exists() or wg.NETWORK.exists())

    def test_what_stops_it_is_said(self) -> None:
        self.installed = False
        self.start()
        self.installed, self.found = True, ""
        self.start()
        said = [
            "wireguard: wireguard-tools could not be installed (no Internet?)",
            "wireguard: vpn.example.test not resolved (DNS)",
        ]
        self.assertEqual((self.said, self.netdev()), (said, ""))

    def test_networkd_that_does_not_take_it_is_said(self) -> None:
        for command in ("systemctl start systemd-networkd.service", "networkctl reload"):
            with self.subTest(command):
                self.failing, self.said[:] = {command}, []
                self.start()
                self.assertEqual(self.said, ["wireguard: networkd did not take the tunnel"])

    def test_a_tunnel_of_an_older_version_stays_until_the_switch(self) -> None:
        self.moved = False
        self.link.touch()
        self.start()
        self.assertEqual((self.netdev(), self.ran), ("", []))
        self.link.unlink()
        self.start(VPN_DNS="10.0.0.1", DOMAIN="ad.example.test")
        self.assertEqual(self.dns, [("otr-wg", ["10.0.0.1"], "ad.example.test")])
        self.link.touch()
        self.start()
        self.assertEqual(len(self.dns), 2)


class Stopping(Tunnel):
    def test_nothing_when_there_is_none(self) -> None:
        wg.stop()
        self.assertEqual((self.ran, self.dns, self.events()), ([], [], ""))

    def test_its_files_and_its_link_go_and_the_dns(self) -> None:
        for case, link, netdev in (("both", True, True), ("link only", True, False), ("files only", False, True)):
            with self.subTest(case):
                if link:
                    self.link.touch()
                wg.NETDEV.parent.mkdir(exist_ok=True)
                wg.NETWORK.write_text("x")
                if netdev:
                    wg.NETDEV.write_text("x")
                self.ran.clear()
                self.dns.clear()
                wg.stop()
                self.assertFalse(wg.NETDEV.exists() or wg.NETWORK.exists() or self.link.exists())
                self.assertEqual(self.dns, ["off"])
                self.assertEqual("ip link del otr-wg" in self.ran, link)
                self.assertIn("networkctl reload", self.ran)
        self.assertEqual(self.events().count("WireGuard tunnel down"), 3)

    def test_down_is_said_only_when_it_is(self) -> None:
        for failing in ("ip link del otr-wg", "networkctl reload"):
            with self.subTest(failing):
                self.link.touch()
                self.failing = {failing}
                wg.stop()
        self.assertNotIn("tunnel down", self.events())


class Looking(Tunnel):
    def test_what_its_state_says(self) -> None:
        self.assertEqual(wg.status(layers()), "wireguard: down")
        (self.folder / "state").write_text("wireguard: why\n")
        self.assertEqual(wg.status(layers()), "wireguard: why")
        self.link.touch()
        for handshake, said in ((0, "no answer from vpn yet"), (-1, "no answer from vpn yet")):
            self.handshake = handshake
            self.assertIn(said, wg.status(layers(VPN_SERVER="vpn")))
        self.patch(wg.time, "time", lambda: 1000.9)
        self.handshake = 990
        kind = "classic key exchange (no pre-shared key)"
        self.assertEqual(wg.status(layers()), f"wireguard: up, last handshake 10 s ago, {kind}")
        (self.folder / "vpn-wg.psk").write_text("k\n")
        self.assertTrue(wg.status(layers()).endswith("ago, post-quantum (pre-shared key)"))
        self.handshake = 2000
        self.assertIn("handshake 0 s ago", wg.status(layers()))

    def test_a_server_that_moved_is_found_again_only_after_three_silent_minutes(self) -> None:
        self.patch(wg.time, "time", lambda: 1000.0)
        wg.check(layers(**SET))  # no link: started
        self.assertIn("Endpoint=192.0.2.5:", self.netdev())
        self.link.touch()
        for handshake, found, moved in ((820, "192.0.2.9", False), (819, "", False), (819, "192.0.2.9", True)):
            with self.subTest(handshake=handshake, found=found):
                self.handshake, self.found = handshake, found
                self.link.touch()
                self.ran.clear()
                wg.check(layers(**SET))
                self.assertEqual("networkctl reload" in self.ran, moved)
        self.assertIn("WireGuard server now at 192.0.2.9:51820", self.events())
        self.link.touch()  # made again by networkd
        self.ran.clear()
        wg.check(layers(**SET))
        self.assertNotIn("networkctl reload", self.ran)

    def test_a_link_that_went_is_made_again(self) -> None:
        wg.check(layers(**SET))
        self.handshake = 10**10  # its files still say the same
        self.ran.clear()
        wg.check(layers(**SET))
        self.assertIn("networkctl reload", self.ran)

    def test_before_the_switch_the_dns_is_put_back_at_each_look(self) -> None:
        self.moved = False
        self.link.touch()
        self.handshake = 10**10
        wg.check(layers(**SET, VPN_DNS="10.0.0.1"))
        self.assertEqual(self.dns, [("otr-wg", ["10.0.0.1"], "")])

    def test_a_new_shared_key_counts_at_once_only_for_this_vpn(self) -> None:
        self.patch(wg, "lock", lambda _: mock.MagicMock(__enter__=lambda *_: True))
        key = "A" * 43 + "="
        wg.psk(layers(**(SET | {"VPN": "openvpn"})), key)
        self.assertEqual(self.netdev(), "")
        self.assertIn("pre-shared key received", self.events())
        wg.psk(layers(**SET), key)
        self.assertIn(f"PresharedKey={key}\n", self.netdev())
        self.patch(wg, "lock", lambda _: mock.MagicMock(__enter__=lambda *_: False))
        wg.NETDEV.unlink()
        wg.psk(layers(**SET), "")
        self.assertEqual(self.netdev(), "")
        self.assertIn("pre-shared key taken away", self.events())
        self.assertIn("the tunnel is busy", self.events())


if __name__ == "__main__":
    unittest.main()
