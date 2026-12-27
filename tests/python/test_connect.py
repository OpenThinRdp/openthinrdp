"""The way to the computer."""

import asyncio
import os
import socket
import time
import unittest
from typing import Any

from fakes import Device
from otr import conf, connect, elsewhere, kerberos, paths
from otr.net import ports
from otr.settings import values


class Ways(Device):
    def test_the_port_of_an_address(self) -> None:
        for given, found in (
            ("pc", ("pc", 3389)),
            ("pc:4000", ("pc", 4000)),
            ("[fd00::1]:4000", ("fd00::1", 4000)),
            ("pc:99999", ("pc", 3389)),
            ("pc:x", ("pc", 3389)),
        ):
            with self.subTest(given):
                self.assertEqual(values.host_port(given), found)

    def test_a_port_knocked_at(self) -> None:
        with socket.create_server(("127.0.0.1", 0)) as server:
            port = server.getsockname()[1]
            self.assertEqual(asyncio.run(ports.state("127.0.0.1", port, 3)), "open")
        self.assertEqual(asyncio.run(ports.state("127.0.0.1", port, 3)), "refused")
        self.patch(ports, "knock", lambda *_: time.sleep(0.3))  # names that no DNS answers for take longer
        self.assertEqual(asyncio.run(ports.state("nobody", port, 0.05)), "silent")

    def test_the_computers_with_remote_desktop_near_here(self) -> None:
        """By name only when it leads back to the same address; this device is not one."""
        names = {"192.0.2.7": "till.example.test", "192.0.2.8": "old-name.example.test"}
        here = {"till": "192.0.2.7", "old-name": "192.0.2.99"}

        def name(address: str) -> tuple[str, list[str], list[str]]:
            if address not in names:
                raise socket.herror
            return names[address], [], [address]

        self.patch(ports, "knock", lambda a, *_: "open" if a in {*names, "192.0.2.5", "192.0.2.9"} else "refused")
        self.patch(socket, "gethostbyaddr", name)
        self.patch(socket, "getaddrinfo", lambda host, *_: [(0, 0, 0, "", (here[host], 0))])
        self.assertEqual(ports.scan("192.0.2.9"), ["192.0.2.5", "till", "192.0.2.8"])

    def test_the_brokers_in_turn(self) -> None:
        self.assertEqual([connect.broker_for(n, "a", ["b", "c"]) for n in range(1, 7)], ["a", "a", "b", "c", "b", "c"])
        self.assertEqual(connect.broker_for(5, "a", []), "a")

    def test_the_computers_to_choose_from(self) -> None:
        cases: tuple[tuple[Any, ...], ...] = (
            ({"SETUP": "workgroup", "BROKER": "a", "CONNECTIONS": "b a"}, ["a", "b"]),
            ({"SETUP": "workgroup", "BROKER": "a"}, []),
            ({"SETUP": "domain", "BROKER": "a", "CONNECTIONS": "b"}, []),
        )
        for settings, hosts in cases:
            with self.subTest(settings):
                self.settings(**settings)
                self.assertEqual(connect.hosts(conf.Layers()), hosts)

    def test_signed_in_elsewhere(self) -> None:
        listed = self.folder / "sessions-elsewhere"
        self.patch(elsewhere, "LISTED", listed)
        listed.write_text("frank|desk2|192.0.2.7\nanna|desk3|\n")
        cases: tuple[tuple[Any, ...], ...] = (
            ("EXAMPLE\\Frank", "desk2 (192.0.2.7)"),
            ("frank@example.test", "desk2 (192.0.2.7)"),
            ("anna", "desk3"),
            ("bob", ""),
        )
        for user, where in cases:
            with self.subTest(user):
                self.assertEqual(elsewhere.of(user), where)
        os.utime(listed, (0, 0))
        self.assertEqual(elsewhere.of("anna"), "")

    def test_the_mac_to_wake(self) -> None:
        self.settings(BROKER="pc", WAKE_MAC="00:11:22:33:44:55")
        (self.folder / "wake").mkdir()
        (self.folder / "wake/other").write_text("aa:bb:cc:dd:ee:ff\n")
        (self.folder / "wake/bad").write_text("aa:bb\n")
        cases: tuple[tuple[Any, ...], ...] = (
            ("pc", "00:11:22:33:44:55"),
            ("other", "aa:bb:cc:dd:ee:ff"),
            ("bad", ""),
            ("unknown", ""),
        )
        for host, mac in cases:
            with self.subTest(host):
                self.assertEqual(connect.wake_mac(conf.Layers(), host), mac)

    def test_why_a_computer_does_not_answer(self) -> None:
        self.patch(connect, "addresses", lambda name: _now([] if name == "nobody" else ["192.0.2.1"]))
        self.patch(connect, "_routed", lambda ip: _now(True))
        self.patch(connect.shell, "answer", lambda *command, **more: _now("64 bytes from 192.0.2.1"))
        self.patch(connect.shutil, "which", lambda name: "/bin/ping")
        for server, state, found in (
            ("nobody", "open", "name"),
            ("pc", "open", "rdp-answers"),
            ("pc", "refused", "rdp-off"),
            ("pc:4000", "silent", "rdp-off"),
        ):
            with self.subTest(server, state=state):
                self.patch(ports, "state", lambda *a, state=state: _now(state))
                self.assertEqual(asyncio.run(connect.diagnose(server)), found)

    def test_the_tunnel_is_up_when_its_device_has_an_address(self) -> None:
        said = "1: lo    inet 127.0.0.1/8 scope host\n7: otr-wg    inet 192.0.2.7/32 scope global otr-wg\n"
        self.patch(connect.shell, "answer", lambda *command, **more: _now(said))
        for vpn, up in (("off", True), ("", True), ("wireguard", True), ("openvpn", False), ("tailscale", False)):
            with self.subTest(vpn):
                self.settings(VPN=vpn)
                self.assertEqual(asyncio.run(connect.tunnel_up(conf.Layers())), up)

    def test_through_a_gateway_unless_it_only_detects(self) -> None:
        cases = (("", "", False), ("gw", "", True), ("gw", "direct", True), ("gw", "detect", False))
        for gateway, use, through in cases:
            with self.subTest(gateway, use=use):
                self.settings(RDP_GATEWAY=gateway, RDP_GATEWAY_USE=use)
                self.assertEqual(connect.via_gateway(conf.Layers()), through)


class Kerberos(Device):
    def test_the_file_of_a_sign_in_with_a_certificate(self) -> None:
        self.settings(DOMAIN="example.test", SIGNIN_KDCS="dc1.example.test")
        self.assertFalse(asyncio.run(kerberos.card_kerberos(conf.Layers(), self.run_folder)))
        self.assertIn("no authority certificate", self.events())
        (self.folder / "etc/ca").mkdir()
        (self.folder / "etc/ca/a.crt").write_text("-----BEGIN CERTIFICATE-----\n")
        self.assertTrue(asyncio.run(kerberos.card_kerberos(conf.Layers(), self.run_folder)))
        self.assertIn(" forwardable = true\n", (self.run_folder / "krb5-signin.conf").read_text())
        written = (self.run_folder / "krb5-signin.conf").read_text()
        anchors = self.run_folder / paths.SIGNIN_CA
        text, mode = anchors.read_text(), anchors.stat().st_mode & 0o777
        self.assertEqual((text, mode), ("-----BEGIN CERTIFICATE-----\n", 0o600))
        self.assertIn(f"FILE:{anchors}", written)
        for line in (
            "default_realm = EXAMPLE.TEST",
            "pkinit_kdc_hostname = dc1.example.test",
            " EXAMPLE = {",
            "  kdc = dc1.example.test",
        ):
            self.assertIn(line, written)


async def _now(value: object) -> object:
    return value


if __name__ == "__main__":
    unittest.main()
