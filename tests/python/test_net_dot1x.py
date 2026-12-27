"""802.1X: what the supplicant says and what the cable does, into the state and the events."""

import base64
import io
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import fakes
from fakes import layers
from otr import secret
from otr.net import Refused, apply, dot1x, dot1x_port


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


class CutBetweenKeyAndCertificate(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.folder = Path(room.name)
        self.cert, self.new = self.folder / "client.crt", self.folder / "client.crt.new"
        self.said: list[str] = []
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

    def test_the_certificate_ready_beside_its_key_takes_its_place(self) -> None:
        self.cert.write_text(self.old[0])
        self.new.write_text(self.fresh[0])
        self.key = self.fresh[1]
        self.start()
        self.assertEqual((self.cert.read_text(), self.new.exists()), (self.fresh[0], False))
        self.assertEqual(len(self.said), 1)

    def test_a_cut_before_the_key_leaves_the_old_pair_and_says_nothing(self) -> None:
        self.cert.write_text(self.old[0])
        self.new.write_text(self.fresh[0])
        self.key = self.old[1]
        self.start()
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


STARTED, FAILED = "CTRL-EVENT-EAP-STARTED", "CTRL-EVENT-EAP-FAILURE"
CERT = "CTRL-EVENT-EAP-PEER-CERT depth=0 subject='/CN=r.example.test'"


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


class Supplicants(unittest.TestCase):
    """What is started, stopped and left alone; systemd and the adapters are stood in for."""

    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.pub, self.private = Path(room.name, "pub"), Path(room.name, "private")
        self.pub.mkdir()
        self.private.mkdir()
        self.ran: list[str] = []
        self.said: list[str] = []
        self.active: set[str] = set()
        self.slept = 0
        self.cabled = True
        self.rooms = 0
        fakes.patch_all(
            self,
            (
                (dot1x, "PUB", self.pub),
                (dot1x, "PRIVATE", self.private),
                (dot1x_port, "PUB", self.pub),
                (dot1x, "make_rooms", self.make_rooms),
                (dot1x, "run", self.run_it),
                (dot1x.shell, "active", lambda name: name in self.active),
                (dot1x, "wired", lambda: ["en0"]),
                (dot1x, "carrier", lambda _: self.cabled),
                (dot1x, "wanted", lambda _: ("run", "x")),
                (dot1x.time, "sleep", self.sleep),
                (dot1x.events, "event", self.said.append),
            ),
        )

    def make_rooms(self) -> None:
        self.rooms += 1

    def run_it(self, *command: str, **_: object) -> subprocess.CompletedProcess[str]:
        self.ran.append(" ".join(command))
        return subprocess.CompletedProcess(command, 0, "", "")

    def sleep(self, _: float) -> None:
        self.slept += 1

    def test_apply_all(self) -> None:
        restart = "systemctl restart --no-block openthinrdp-dot1x@en0.service"
        same = dot1x.signature(("run", "x"))
        for name, sig, active, state, ran in (
            ("the same and running", same, True, "", []),
            ("new settings", "old", True, "", [restart]),
            ("stopped", same, False, "", [restart]),
            ("incomplete is left there", same, False, "incomplete: x", []),
        ):
            with self.subTest(name):
                self.ran.clear()
                (self.private / "en0.sig").write_text(sig)
                (self.private / "en0.hold").write_text("1")
                (self.pub / "en0").write_text(state)
                self.active = {dot1x.unit("en0")} if active else set()
                dot1x.apply_all(layers(DOT1X="peap"))
                self.assertEqual(self.ran, ran)
                self.assertEqual((self.private / "en0.hold").exists(), not ran)

    def test_apply_all_off(self) -> None:
        dot1x.apply_all(layers(DOT1X="off"))
        self.assertEqual(self.ran, [])
        (self.pub / "en0").write_text("authenticated")
        (self.private / "en0.hold").write_text("1")
        dot1x.apply_all(layers(DOT1X="off"))
        self.assertEqual(self.ran, ["systemctl stop --no-block openthinrdp-dot1x@*.service"])
        self.assertEqual([*self.pub.iterdir(), *self.private.glob("*.hold")], [])

    def test_an_adapter_with_nothing_yet(self) -> None:
        dot1x.apply_all(layers(DOT1X="peap"))  # no hold, no signature
        dot1x.wait("en0", 1)  # no state
        self.assertEqual(self.rooms, 2)

    def test_status(self) -> None:
        self.assertEqual(dot1x.status(layers(DOT1X="off")), "off")
        with mock.patch.object(dot1x.eap, "warning", return_value=""):
            self.assertEqual(dot1x.status(layers(DOT1X="tls")), "tls, not started (no wired adapter configured yet)")
            for name, text in (("en1", "no link"), ("en0", "authenticated"), (".en0.new", "half")):
                (self.pub / name).write_text(text)
            self.assertEqual(dot1x.status(layers(DOT1X="tls")), "en0: authenticated; en1: no link")
        with mock.patch.object(dot1x.eap, "warning", return_value="WARNING: x"):
            self.assertTrue(dot1x.status(layers(DOT1X="tls")).endswith("no link - WARNING: x"))

    def test_wait_ends_with_an_answer(self) -> None:
        for state in ("authenticated (PEAP)", "failed: x", "no authenticator: x", "incomplete: x"):
            with self.subTest(state):
                self.active, self.slept = {dot1x.unit("en0")}, 0
                (self.pub / "en0").write_text(state)
                dot1x.wait("en0")
                self.assertEqual(self.slept, 0)

    def test_wait_starts_what_is_not_running_and_gives_up(self) -> None:
        (self.pub / "en0").write_text("authenticated: of before")
        dot1x.wait("en0", 7)
        self.assertEqual(
            self.ran,
            ["systemctl start --no-block openthinrdp-dot1x@en0.service", "ip link set en0 up"],
        )
        self.assertEqual(self.slept, 14)
        self.active, self.cabled, self.slept = {dot1x.unit("en0")}, False, 0
        dot1x.wait("en0")
        self.assertEqual(self.slept, 10)
        self.slept = 0
        with mock.patch.object(dot1x, "carrier", lambda _: True):
            dot1x.wait("en0")
        self.assertEqual(self.slept, 80)

    def test_a_new_secret_reaches_the_wifi_and_the_supplicants(self) -> None:
        for security, written, calls, said in (("peap", True, 1, 0), ("tls", False, 1, 1), ("psk", True, 0, 0)):
            with self.subTest(security):
                (self.private / "en0.hold").write_text("1")
                self.said.clear()
                with (
                    mock.patch.object(dot1x.conf, "Layers", return_value=layers(WIFI_SECURITY=security)),
                    mock.patch.object(dot1x.wifi, "update", return_value=written) as update,
                    mock.patch.object(dot1x, "apply_all") as apply_all,
                ):
                    dot1x._changed()
                self.assertEqual((update.call_count, apply_all.call_count, len(self.said)), (calls, 1, said))
                self.assertFalse((self.private / "en0.hold").exists())

    def test_the_password_is_one_line_of_1_to_256_characters(self) -> None:
        with mock.patch.object(dot1x, "keep") as keep, mock.patch.object(dot1x, "_changed") as changed:
            for sent in ("", "x" * 257, "\nx"):
                self.assertRaisesRegex(Refused, "1 to 256", dot1x.password, sent)
            for sent in ("x", "x" * 256 + "\nmore"):
                self.rooms = 0
                self.assertEqual((dot1x.password(sent), self.rooms), ("password", 1))
                self.assertEqual(keep.call_args.args[1], sent.split("\n")[0] + "\n")
        self.assertEqual((keep.call_count, changed.call_count), (2, 2))

    def test_main(self) -> None:
        with (
            mock.patch.object(dot1x, "supervise") as supervise,
            mock.patch.object(dot1x, "wait") as wait,
            mock.patch.object(dot1x, "apply_all") as apply_all,
            mock.patch.object(dot1x, "receive", return_value=7) as receive,
            mock.patch.object(dot1x.conf, "Layers", return_value=layers(DOT1X="off")),
            mock.patch("sys.stdout", new_callable=io.StringIO) as out,
            mock.patch("sys.stderr", new_callable=io.StringIO),
        ):
            (self.pub / "en0").write_text("x")
            self.assertEqual([dot1x.main(a) for a in (["run", "en0"], ["wait", "en0"], ["apply"])], [0, 0, 0])
            self.assertEqual((supervise.call_count, wait.call_count, apply_all.call_count), (1, 0, 1))
            self.assertEqual((dot1x.main(["stop", "en0"]), (self.pub / "en0").exists()), (0, False))
            self.assertEqual(dot1x.main(["stop", "en0"]), 0)
            self.assertEqual(self.ran[-1], "systemctl stop --no-block openthinrdp-dot1x@en0.service")
            self.assertEqual((dot1x.main(["status"]), out.getvalue()), (0, "off\n"))
            self.assertEqual([dot1x.main([what]) for what in ("password", "client")], [7, 7])
            self.assertEqual([c.args for c in receive.call_args_list], [(dot1x.password, 4096), (dot1x.client, 262144)])
            self.assertEqual(dot1x.main(["x"]), 2)
        with (
            mock.patch.object(dot1x, "wait") as wait,
            mock.patch.object(dot1x.conf, "Layers", return_value=layers(DOT1X="peap")),
        ):
            dot1x.main(["wait", "en0"])
        self.assertEqual(wait.call_count, 1)
        command = [sys.executable, "-m", "otr.net.dot1x", "password"]  # nothing sent: refused
        self.assertEqual(subprocess.run(command, input=b"", capture_output=True, check=False).returncode, 1)


class Client(unittest.TestCase):
    """The certificate and the key the manager sends, with the real openssl."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.room = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.room.name)
        cls.ssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", "key", "-out", "crt", "-subj", "/CN=thin1")
        cls.ssl("genpkey", "-algorithm", "RSA", "-out", "other")
        cls.ssl("pkey", "-in", "key", "-aes256", "-passout", "pass:pw", "-out", "locked")
        cls.ssl(
            "x509",
            "-in",
            "crt",
            "-key",
            "key",
            "-not_before",
            "20000101000000Z",
            "-not_after",
            "20010101000000Z",
            "-out",
            "old",
        )
        export = ("pkcs12", "-export", "-in", "crt", "-inkey", "key", "-passout", "pass:pw")
        cls.ssl(*export, "-certfile", "old", "-out", "p12")
        cls.ssl(*export, "-legacy", "-out", "legacy")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.room.cleanup()

    @classmethod
    def ssl(cls, *arguments: str) -> None:
        subprocess.run(["openssl", *arguments], cwd=cls.dir, check=True, capture_output=True)

    def pem(self, *names: str) -> str:
        return "".join((self.dir / name).read_text() for name in names)

    # the made-up password of the test
    # nosemgrep: python.lang.security.audit.hardcoded-password-default-argument.hardcoded-password-default-argument
    def sent(self, name: str, password: str = "pw") -> str:
        return f"PASSWORD={password}\nPKCS12={base64.b64encode((self.dir / name).read_bytes()).decode()}\n"

    def checked(self, sent: str) -> tuple[str, str, str, str]:
        with tempfile.TemporaryDirectory() as room:
            return dot1x._checked(Path(room), sent)

    def test_taken(self) -> None:
        for name, sent, certificates in (
            ("pem", self.pem("crt", "key"), 1),
            ("an encrypted key", "PASSWORD=pw\n" + self.pem("crt", "locked"), 1),
            ("pkcs12 with its chain", self.sent("p12"), 2),
            ("pkcs12 of the old algorithms", self.sent("legacy"), 1),
        ):
            with self.subTest(name):
                found, key, subject, until = self.checked(sent)
                self.assertEqual(found.count("BEGIN CERTIFICATE"), certificates)
                self.assertIn("-----BEGIN PRIVATE KEY-----", key)
                self.assertEqual(subject, "CN=thin1")
                self.assertRegex(until, r"20\d\d GMT$")

    def test_refused(self) -> None:
        for why, sent in (
            ("not valid base64", "PKCS12=!!!\n"),
            ("cannot be opened", self.sent("p12", "bad")),
            ("no certificate", self.pem("key")),
            ("no private key", self.pem("crt")),
            ("cannot be read", self.pem("crt", "locked")),
            ("does not belong", self.pem("crt", "other")),
            ("expired on .*2001", self.pem("old", "key")),
        ):
            with self.subTest(why):
                self.assertRaisesRegex(Refused, why, self.checked, sent)

    def test_a_pkcs12_with_a_certificate_alone(self) -> None:
        with mock.patch.object(dot1x, "_openssl", lambda _, *words: "x" if "-clcerts" in words else ""):
            self.assertRaisesRegex(Refused, "has no private key", self.checked, self.sent("p12"))

    def test_kept(self) -> None:
        said: list[str] = []
        with (
            mock.patch.object(dot1x, "make_rooms") as rooms,
            mock.patch.object(dot1x, "PRIVATE", self.dir),
            mock.patch.object(dot1x.eap, "DIR", self.dir / "eap/sub"),
            mock.patch.object(dot1x.eap, "CERT", self.dir / "eap/sub/client.crt"),
            mock.patch.object(dot1x, "keep") as keep,
            mock.patch.object(dot1x, "_changed") as changed,
            mock.patch.object(dot1x.events, "event", said.append),
        ):
            for _ in range(2):
                self.assertRegex(dot1x.client(self.pem("crt", "key")), "^client CN=thin1, valid until ")
        self.assertIn("BEGIN CERTIFICATE", (self.dir / "eap/sub/client.crt").read_text())
        self.assertIn("PRIVATE KEY", keep.call_args.args[1])
        self.assertEqual((changed.call_count, len(said), rooms.call_count), (2, 2, 2))

    def test_many_beginnings_without_an_end_cost_no_more_than_one(self) -> None:
        text = "-----BEGIN CERTIFICATE-----\n" * 4000
        start = time.monotonic()
        self.assertEqual(dot1x._pem(text, "CERTIFICATE"), "")
        self.assertLess(time.monotonic() - start, 1)


if __name__ == "__main__":
    unittest.main()
