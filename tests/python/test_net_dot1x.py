"""802.1X: what the supplicant says and what the cable does, into the state and the events."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from otr.net import dot1x_port


class Port(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.said: list[str] = []
        self.renewed: list[str] = []
        for patch in (
            mock.patch.object(dot1x_port, "PUB", Path(room.name)),
            mock.patch.object(dot1x_port, "PRIVATE", Path(room.name)),
            mock.patch.object(dot1x_port.events, "event", self.said.append),
            mock.patch.object(dot1x_port, "renew", self.renewed.append),
        ):
            patch.start()
            self.addCleanup(patch.stop)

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
