"""802.1X: what the supplicant says and what the cable does, into the state and the events."""

import base64
import io
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

import fakes
from fakes import layers
from otr.net import Refused, dot1x, dot1x_port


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

    room: ClassVar[tempfile.TemporaryDirectory[str]]
    dir: ClassVar[Path]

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
