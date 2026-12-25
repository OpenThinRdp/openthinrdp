"""802.1X: what the supplicant says and what the cable does, into the state and the events."""

import tempfile
import unittest
from pathlib import Path

from unittest import mock

import fakes
from fakes import layers
from otr import secret
from otr.net import apply, dot1x, dot1x_port


class Written(unittest.TestCase):
    def test_nothing_is_said_received_that_was_not_written(self) -> None:
        with tempfile.TemporaryDirectory() as room:
            Path(room, "file").write_text("")  # no folder can be made under a file
            said: list[str] = []
            plain = {name: Path(room, "file", name) for name in secret.PLAIN}
            with (
                mock.patch.object(secret, "PLAIN", plain),
                mock.patch.object(secret, "SEALED", Path(room, "sealed")),
                mock.patch.object(secret, "enabled", return_value=False),
                mock.patch.object(dot1x, "make_rooms"),
                mock.patch.object(dot1x, "PRIVATE", Path(room)),
                mock.patch.object(dot1x, "_changed"),
                mock.patch.object(dot1x, "_checked", return_value=("CERT", "KEY", "CN=x", "2030")),
                mock.patch.object(dot1x.eap, "DIR", Path(room, "eap")),
                mock.patch.object(dot1x.eap, "CERT", Path(room, "eap/client.crt")),
                mock.patch.object(dot1x.events, "event", said.append),
            ):
                for take in (dot1x.password, dot1x.client):
                    with self.subTest(take.__name__):
                        self.assertRaisesRegex(dot1x.Refused, "could not be written", take, "secret")
            self.assertEqual(said, [])
            self.assertFalse(Path(room, "eap/client.crt").exists())


class Steps(unittest.TestCase):
    def test_a_network_step_that_fails_stops_neither_802_1x_nor_the_rest(self) -> None:
        def broken(_settings: object) -> bool:
            raise ValueError("not an address")

        with (
            mock.patch.object(apply, "write", broken),
            mock.patch.object(apply, "NETDIR", Path("/nowhere")),
            mock.patch.object(apply, "switched", return_value=True),
            mock.patch.object(apply, "wifi_units") as wifi,
            mock.patch.object(apply.dot1x, "apply_all") as port,
            mock.patch.object(apply.events, "event") as said,
        ):
            apply.apply(layers())
        self.assertEqual((wifi.call_count, port.call_count), (1, 1))
        self.assertIn("not an address", said.call_args[0][0])


class Port(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.said: list[str] = []
        self.renewed: list[str] = []
        fakes.patch_all(
            self,
            (
                (dot1x_port, "PUB", Path(room.name)),
                (dot1x_port, "PRIVATE", Path(room.name)),
                (dot1x_port.events, "event", self.said.append),
                (dot1x_port, "renew", self.renewed.append),
            ),
        )

    def hear(self, mode: str, *lines: str) -> dot1x_port.Port:
        port = dot1x_port.Port("en0", mode)
        for line in lines:
            port.said(line)
        return port

    def test_in_then_the_address_asked_again(self) -> None:
        self.hear(
            "peap",
            "CTRL-EVENT-EAP-PEER-CERT depth=0 subject='/CN=radius.example.test/O=x' hash=1",
            "CTRL-EVENT-EAP-SUCCESS done",
            "CTRL-EVENT-EAP-SUCCESS again",
        )
        self.assertEqual(dot1x_port.state("en0"), "authenticated (PEAP, server radius.example.test)")
        self.assertEqual(self.renewed, ["en0"])

    def test_a_refused_password_is_not_tried_again_for_an_hour(self) -> None:
        port = self.hear("peap", "EAP-MSCHAPV2: failure E=691", "CTRL-EVENT-EAP-FAILURE")
        self.assertTrue(port.held)
        self.assertRegex(dot1x_port.state("en0"), r"^failed: password refused by the server: next try at \d\d:\d\d")

    def test_a_certificate_of_the_server_not_accepted_waits_for_nothing(self) -> None:
        port = self.hear(
            "peap",
            "CTRL-EVENT-EAP-TLS-CERT-ERROR reason=1 depth=0 subject='/CN=x' err='Domain suffix mismatch'",
            "CTRL-EVENT-EAP-FAILURE",
        )
        self.assertFalse(port.held)
        self.assertEqual(
            dot1x_port.state("en0"), "failed: certificate of the server not accepted: Domain suffix mismatch (/CN=x)"
        )

    def test_cable(self) -> None:
        port = dot1x_port.Port("en0", "tls")
        asked = [port.cable(True, t) for t in (0, 1, 2, 3, 8, dot1x_port.NOAUTH, dot1x_port.NOAUTH + 1)]
        self.assertEqual(asked, [False, False, True, False, True, False, False])
        self.assertEqual(dot1x_port.state("en0"), "no authenticator: DHCP without 802.1X")
        port.cable(False, 20)
        self.assertEqual(dot1x_port.state("en0"), "no link")
        self.assertIn("802.1X: link down on en0", self.said)


if __name__ == "__main__":
    unittest.main()
