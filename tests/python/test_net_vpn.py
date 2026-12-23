"""The VPN: the command of OpenVPN, the DNS of a tunnel on the old network, what the manager may send, Tailscale."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from otr.net import openvpn, tailscale, tunnel, vpn, wg


class Room(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.said: list[str] = []
        self.stored: dict[str, str] = {}
        self.patch(openvpn.events, "event", self.said.append)
        for kind in (openvpn, wg):
            self.patch(kind, "store_secret", lambda name, text: self.stored.update({name: text}) or True)
        self.patch(wg, "forget_secret", lambda name: self.stored.pop(name, None))
        self.patch(openvpn, "_restart_openvpn", lambda get: None)

    def patch(self, target: object, name: str, value: object) -> None:
        patch = mock.patch.object(target, name, value)
        patch.start()
        self.addCleanup(patch.stop)


class OpenVpn(Room):
    def test_routes_of_the_settings_as_openvpn_takes_them(self) -> None:
        command = openvpn.openvpn_command({"VPN_ROUTES": "10.1.0.0/16, 10.2.3.4"}.get, Path("p"), Path("nothing"))
        self.assertEqual(command[3:9], ["--route", "10.1.0.0", "255.255.0.0", "--route", "10.2.3.4", "255.255.255.255"])
        self.assertNotIn("--auth-user-pass", command)

    def test_profile(self) -> None:
        nothing = {}.get
        self.assertEqual(openvpn.profile(nothing, "client\nremote vpn.example.test 1194\n"), "profile")
        self.assertIn("(vpn.example.test:1194)", self.said[-1])
        for sent, why in (
            ("dev tun\n", "not an OpenVPN"),
            ("client\nup /bin/x\n", "runs commands"),
            ("client\n '--plugin' x\n", "runs commands"),
            ("client\nmanagement 127.0.0.1 1\n", "runs commands"),
        ):
            with self.subTest(sent), self.assertRaisesRegex(openvpn.Refused, why):
                openvpn.profile(nothing, sent)

    def test_account_and_shared_key(self) -> None:
        nothing = {}.get
        openvpn.auth(nothing, "user\nsecret\n")
        self.assertEqual(self.stored["vpn-openvpn.auth"], "user\nsecret\n")
        self.assertRaises(openvpn.Refused, openvpn.auth, nothing, "user\n")
        key = "A" * 43 + "="
        wg.psk(nothing, f" {key}\n")
        self.assertEqual(self.stored["vpn-wg.psk"], key + "\n")
        self.assertRaises(wg.Refused, wg.psk, nothing, "short")
        wg.psk(nothing, "")
        self.assertNotIn("vpn-wg.psk", self.stored)


class OldDns(Room):
    """Until the switch the servers of the tunnel go in front of resolv.conf, and come out again."""

    def test_in_front_and_back(self) -> None:
        resolv = self.room / "resolv.conf"
        resolv.write_text("search lan\nnameserver 192.0.2.1\nnameserver 192.0.2.2\n", encoding="utf-8")
        self.patch(tunnel, "RESOLV", resolv)
        self.patch(tunnel, "RESOLV_BEFORE", self.room / "before")
        self.patch(tunnel, "switched", lambda: False)
        before = resolv.read_text(encoding="utf-8")
        for _ in range(2):
            tunnel.dns_on("tun0", ["10.8.0.1", "10.8.0.2"], "example.test")
        self.assertEqual(
            resolv.read_text(encoding="utf-8"),
            f"{tunnel.OURS}\nsearch example.test lan\nnameserver 10.8.0.1\nnameserver 10.8.0.2\nnameserver 192.0.2.1\n",
        )
        tunnel.dns_off()
        self.assertEqual(resolv.read_text(encoding="utf-8"), before)


class Tailscale(Room):
    def test_state(self) -> None:
        self.patch(tailscale.shutil, "which", lambda name: name)
        for found, line, said in (
            (
                {"BackendState": "NeedsLogin", "AuthURL": "https://login.example.test/a b"},
                "signin https://login.example.test/ab",
                "tailscale: sign in at https://login.example.test/ab",
            ),
            ({}, "down", "tailscale: down"),
            ({"BackendState": "Starting"}, "other Starting", "tailscale: Starting"),
        ):
            with self.subTest(line), mock.patch.object(tailscale, "_state", return_value=found):
                self.assertEqual((tailscale.line(), tailscale.status()), (line, said))

    def test_the_periodic_check_leaves_a_tailnet_that_is_up_alone(self) -> None:
        self.patch(tailscale.shutil, "which", lambda name: name)
        self.patch(tailscale, "line", lambda: "up")
        self.patch(tailscale, "_write", lambda text: None)
        for state, again in (("Running", False), ("NeedsLogin", True)):
            ups: list[int] = []
            with (
                self.subTest(state),
                mock.patch.object(tailscale, "_state", return_value={"BackendState": state}),
                mock.patch.object(tailscale, "up", lambda: ups.append(1)),
                mock.patch.object(tailscale, "run", return_value=mock.Mock(returncode=0)),
            ):
                vpn.check({"VPN": "tailscale"}.get)
                self.assertEqual(bool(ups), again)


if __name__ == "__main__":
    unittest.main()
