"""802.1X: what the supplicant says and what the cable does, into the state and the events."""

import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import fakes
import places
from fakes import layers
from net_dot1x_room import CERT, FAILED, STARTED
from otr import secret
from otr.net import apply, dot1x, dot1x_port


class Written(unittest.TestCase):
    def test_nothing_is_said_received_that_was_not_written(self) -> None:
        room = self.enterContext(tempfile.TemporaryDirectory())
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


class CutBetweenKeyAndCertificate(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = places.folder_of(self)
        self.cert, self.new = self.folder / "client.crt", self.folder / "client.crt.new"
        self.said: list[str] = []
        self.key = ""
        key = mock.Mock(**{"read.side_effect": lambda: self.key})
        for module, name, value in (
            (dot1x, "make_rooms", lambda: None),
            (dot1x, "PRIVATE", self.folder),
            (dot1x, "PUB", self.folder / "pub"),
            (dot1x.eap, "CERT", self.cert),
            (dot1x.eap, "CLIENT_KEY", key),
            (dot1x.paths, "STATE", self.folder),
            (dot1x.events, "event", self.said.append),
        ):
            patch = mock.patch.object(module, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.old, self.fresh = self.pair("old"), self.pair("fresh")

    def pair(self, name: str) -> tuple[str, str]:
        key, cert = self.folder / f"{name}.key", self.folder / f"{name}.pem"
        command = ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", f"/CN={name}"]
        subprocess.run([*command, "-keyout", key, "-out", cert], check=True, capture_output=True)
        return cert.read_text(), key.read_text()

    def start(self) -> None:
        dot1x.apply_all(layers(DOT1X="off"))

    def _start_with_a_new_one(self, key: str) -> None:
        """The start with the certificate in use, a new one ready beside it and KEY."""
        self.cert.write_text(self.old[0])
        self.new.write_text(self.fresh[0])
        self.key = key
        self.start()

    def test_the_certificate_ready_beside_its_key_takes_its_place(self) -> None:
        self._start_with_a_new_one(self.fresh[1])
        self.assertEqual((self.cert.read_text(), self.new.exists()), (self.fresh[0], False))
        self.assertEqual(len(self.said), 1)

    def test_a_cut_before_the_key_leaves_the_old_pair_and_says_nothing(self) -> None:
        self._start_with_a_new_one(self.old[1])
        self.assertEqual((self.cert.read_text(), self.said), (self.old[0], []))

    def test_a_pair_that_does_not_belong_together_is_said_once(self) -> None:
        self.cert.write_text(self.old[0])
        self.key = self.fresh[1]
        self.start()
        self.start()
        self.assertEqual(len(self.said), 1)
        self.assertIn("do not belong together", self.said[0])


class Steps(unittest.TestCase):
    def test_a_network_step_that_fails_stops_neither_802_1x_nor_the_rest(self) -> None:
        def broken(_settings: object, _folder: Path) -> bool:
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


class Waits(unittest.TestCase):
    """How long after a refusal the next try is: an hour only once the password has gone."""

    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        fakes.patch_all(
            self,
            (
                (dot1x_port, "PUB", self.room),
                (dot1x_port, "PRIVATE", self.room),
                (dot1x_port.events, "event", lambda _: None),
                (dot1x_port, "renew", lambda _: None),
            ),
        )

    def waited(self, early: int, *lines: str) -> tuple[int, int]:
        port = dot1x_port.Port("en0", "peap", early)
        for line in lines:
            port.said(line)
        end = int((self.room / "en0.hold").read_text().split()[0])
        return round((end - time.monotonic()) / 5) * 5, port.early

    def test_table(self) -> None:
        for name, early, lines, found in (
            ("a silent RADIUS", 0, (STARTED, FAILED), (15, 1)),
            ("again", 3, (STARTED, FAILED), (120, 4)),
            ("for long", 40, (STARTED, FAILED), (3600, 41)),
            ("the server seen", 2, (STARTED, CERT, FAILED), (3600, 0)),
            ("the server seen in the try before", 0, (CERT, STARTED, FAILED), (15, 1)),
            ("the password refused", 0, (STARTED, "EAP-MSCHAPV2: failure E=691", FAILED), (3600, 0)),
        ):
            with self.subTest(name):
                self.assertEqual(self.waited(early, *lines), found)
                self.assertEqual("password arrives" in (self.room / "en0").read_text(), found[1] == 0)

    def test_getting_in_starts_the_count_again_and_the_count_outlives_the_supplicant(self) -> None:
        port = dot1x_port.Port("en0", "peap", 4)
        port.said("CTRL-EVENT-EAP-SUCCESS")
        self.assertEqual(port.early, 0)
        seen: list[int] = []

        def follow(port: dot1x_port.Port, _supplicant: object) -> None:
            seen.append(port.early)
            port.said(FAILED)
            if len(seen) == 3:
                (self.room / "sys/en0").rmdir()

        (self.room / "sys/en0").mkdir(parents=True)
        with (
            mock.patch.object(dot1x_port, "SYS", self.room / "sys"),
            mock.patch.object(dot1x_port, "wanted", return_value=("run", "x")),
            mock.patch.object(dot1x_port, "_held"),
            mock.patch.object(dot1x_port, "_follow", follow),
            mock.patch.object(dot1x_port.subprocess, "Popen"),
            mock.patch.object(dot1x_port.conf, "Layers", return_value=layers(DOT1X="peap")),
        ):
            dot1x_port.supervise("en0")
        self.assertEqual(seen, [0, 1, 2])


if __name__ == "__main__":
    unittest.main()
