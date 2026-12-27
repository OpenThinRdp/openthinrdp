"""802.1X on one adapter, line by line and second by second; the files of networkd and wpa_supplicant word for word."""

import os
import stat
import time
import unittest
from functools import partial
from unittest import mock

from net_talk_room import Room
from otr.net import dot1x_port, eap
from recorder import in_turn, settings


class Wanted(Room):
    def test_the_rooms(self) -> None:
        old = os.umask(0)
        self.addCleanup(os.umask, old)
        dot1x_port.make_rooms()
        dot1x_port.make_rooms()
        modes = [stat.S_IMODE(p.stat().st_mode) for p in (self.pub, self.private)]
        self.assertEqual(modes, [0o755, 0o700])

    def test_off_incomplete_or_run(self) -> None:
        self.patch((dot1x_port.shutil, "which", lambda _: None), (eap, "missing", lambda *_: "no identity"))
        self.patch((eap, "block", lambda _, mode: [f"eap={mode}"]))
        self.assertEqual(dot1x_port.wanted(settings({"DOT1X": "off"})), ("off", ""))
        on = settings({"DOT1X": "peap"})
        self.assertEqual(dot1x_port.wanted(on), ("incomplete", "wpasupplicant missing"))
        self.patch((dot1x_port.shutil, "which", lambda name: name))
        self.assertEqual(dot1x_port.wanted(on), ("incomplete", "no identity"))
        self.patch((eap, "missing", lambda *_: ""))
        text = f"ctrl_interface={self.private}/ctrl\nap_scan=0\nnetwork={{\n\tkey_mgmt=IEEE8021X\n\teapol_flags=0\n"
        self.assertEqual(dot1x_port.wanted(on), ("run", text + "\teap=peap\n}\n"))


class Said(Room):
    def port(self, *lines: str, mode: str = "peap", early: int = 0) -> dot1x_port.Port:
        self.pub.mkdir(exist_ok=True)
        self.private.mkdir(parents=True, exist_ok=True)
        port = dot1x_port.Port("en0", mode, early)
        for line in lines:
            port.said(line)
        return port

    def test_the_name_of_the_server_comes_from_the_network(self) -> None:
        cert = "CTRL-EVENT-EAP-PEER-CERT depth=0 subject='/CN=a b<x>\x07" + "n" * 90 + "/O=y'"
        self.assertEqual(self.port(cert).server, "abx" + "n" * 61)
        self.assertEqual(dot1x_port._quoted("err", "err='" + "e" * 130 + "\x07'"), "e" * 120)
        self.assertEqual(dot1x_port._quoted("err", "nothing"), "")
        self.assertFalse(self.port(cert.replace("depth=0", "depth=1")).trusted)

    def test_a_new_try_forgets_what_was_said_of_the_last(self) -> None:
        port = self.port("EAP-TLV: Result TLV - Failure")
        self.assertEqual((port.kind, port.why), ("password", "user or password refused by the server"))
        port.trusted = True
        port.said("CTRL-EVENT-EAP-STARTED")
        self.assertEqual((port.heard, port.kind, port.why, port.trusted), (True, "", "", False))

    def test_why_it_was_refused(self) -> None:
        self.assertEqual(self.port("MSCHAPV2: Failure").why, "password refused by the server")
        later = self.port(
            "CTRL-EVENT-EAP-TLS-CERT-ERROR err='x' subject='y'", "MSCHAPV2 failure", "EAP-TLV: Result Failure"
        )
        self.assertEqual((later.kind, later.why), ("cert", "certificate of the server not accepted: x (y)"))
        for mode, what in (
            ("tls", "certificate, account or network policy"),
            ("peap", "user, password or network policy"),
        ):
            (self.pub / "en0").unlink(missing_ok=True)
            self.port("CTRL-EVENT-EAP-FAILURE", mode=mode)
            self.assertIn(f"failed: refused by the server ({what})", dot1x_port.state("en0"))

    def test_the_same_failure_is_said_once(self) -> None:
        port = self.port("CTRL-EVENT-EAP-FAILURE", mode="tls")
        self.assertEqual(len(self.said), 1)  # at once
        port = self.port("CTRL-EVENT-EAP-FAILURE", mode="tls")
        self.assertEqual(
            self.said, ["802.1X: failed on en0: refused by the server (certificate, account or network policy)"]
        )
        self.assertEqual((port.why, port.kind, port.held, self.renewed), ("", "", False, []))

    def test_in_and_out(self) -> None:
        port = self.port("CTRL-EVENT-EAP-SUCCESS", mode="tls", early=3)
        self.assertEqual((port.authed, port.heard, port.early), (True, True, 0))
        self.assertEqual(self.said, ["802.1X: authenticated on en0 (EAP-TLS)"])
        port.said("CTRL-EVENT-EAP-FAILURE")
        self.assertEqual((port.authed, self.renewed), (False, ["en0", "en0"]))

    def test_how_long_until_the_next_try(self) -> None:
        now = time.time()
        for early, sent, wait, after in (
            (0, False, 15, 1),
            (3, False, 120, 4),
            (20, False, 3600, 21),
            (2, True, 3600, 0),
        ):
            with self.subTest(early=early, sent=sent), mock.patch("time.time", return_value=now):
                port = self.port(*["MSCHAPV2 failure"] * sent, "CTRL-EVENT-EAP-FAILURE", early=early)
                held = (self.private / "en0.hold").read_text().split("\n")
                self.assertEqual((int(held[0]) - 1000, port.early, port.held), (wait, after, True))
                self.assertEqual(held[1], dot1x_port.state("en0"))
                when = time.strftime("%H:%M", time.localtime(now + wait))
                more = ", or as soon as a new password arrives" if sent else ""
                self.assertTrue(held[1].endswith(f": next try at {when}{more}"), held[1])
        self.assertEqual(stat.S_IMODE((self.private / "en0.hold").stat().st_mode), 0o600)

    def test_once_the_tunnel_is_made_the_password_may_have_gone(self) -> None:
        cert = "CTRL-EVENT-EAP-PEER-CERT depth=0 subject='/CN=r'"
        self.port(cert, "CTRL-EVENT-EAP-FAILURE")
        self.assertEqual(int((self.private / "en0.hold").read_text().split("\n")[0]), 4600)


class Cable(Room):
    def setUp(self) -> None:
        super().setUp()
        self.pub.mkdir()
        self.port = dot1x_port.Port("en0", "tls")

    def test_asked_twice_then_left_to_dhcp(self) -> None:
        asked = [self.port.cable(True, t) for t in (0, 1.9, 2, 7.9, 8, 14.9)]
        self.assertEqual(asked, [False, False, True, False, True, False])
        self.assertEqual(dot1x_port.state("en0"), "authenticating")
        self.assertFalse(self.port.cable(True, 15))
        self.assertEqual(dot1x_port.state("en0"), "no authenticator: DHCP without 802.1X")
        self.port.cable(True, 40)
        self.assertEqual(len(self.said), 1)

    def test_plugged_again_from_the_start(self) -> None:
        self.port.cable(False, 0)
        self.assertEqual((dot1x_port.state("en0"), self.said), ("no link", []))
        self.port.cable(True, 100)
        self.port.heard = True
        self.assertFalse(self.port.cable(True, 120))  # the switch answered: not asked
        self.port.authed = True
        self.assertFalse(self.port.cable(False, 121))
        self.assertEqual((self.port.authed, self.port.heard), (False, False))
        self.port.cable(True, 200)
        self.assertEqual((dot1x_port.state("en0"), self.port.cable(True, 202)), ("authenticating", True))

    def test_what_is_known_is_not_said_again(self) -> None:
        for state, authed in (("failed: x", False), ("authenticated (PEAP)", True)):
            (self.pub / "en0").write_text(state)
            port = dot1x_port.Port("en0", "peap")
            port.authed = authed
            port.cable(True, 0)
            self.assertEqual(dot1x_port.state("en0"), state)


class Heard(Room):
    def test_whole_lines_as_they_come(self) -> None:
        read, write = os.pipe()
        self.addCleanup(os.close, read)
        lines = dot1x_port._heard(read)
        os.write(write, b"one\ntw")
        self.assertEqual(next(lines), [b"one"])
        started = time.perf_counter()
        self.assertEqual(next(lines), [])  # nothing: an empty round after a second
        self.assertGreater(time.perf_counter() - started, 0.9)
        os.write(write, b"o\n" + b"x" * 20000 + b"\n")
        got = next(lines) + next(lines)
        self.assertEqual((got[0], len(got[1])), (b"two", 20000))
        os.close(write)
        self.assertEqual(list(lines), [])

    def followed(self, rounds: list[list[bytes]], there: bool = True, held: bool = False) -> list[str]:
        if there:
            (self.sys / "en0").mkdir(parents=True, exist_ok=True)
        port = mock.Mock(nic="en0", held=held, **{"cable.return_value": True})
        self.patch((dot1x_port, "_heard", lambda _: iter(rounds)), (dot1x_port, "carrier", lambda nic: f"of {nic}"))
        with mock.patch("builtins.print") as shown:
            dot1x_port._follow(port, mock.Mock())
        self.port, self.shown = port, [c.args[0] for c in shown.call_args_list]
        return self.ran.lines

    def test_what_the_supplicant_says_goes_to_the_journal_and_the_port(self) -> None:
        ran = self.followed([[b"a \xff", b"b"]])
        self.assertEqual(self.shown, ["a \ufffd", "b"])
        self.assertEqual([c.args[0] for c in self.port.said.call_args_list], self.shown)
        self.assertEqual(ran, [f"wpa_cli -p {self.private}/ctrl -i en0 reassociate"])
        self.port.cable.assert_called_once_with("of en0", 1000.0)

    def test_an_adapter_unplugged_or_a_password_refused_ends_it(self) -> None:
        end = f"wpa_cli -p {self.private}/ctrl -i en0 terminate"
        self.assertEqual(self.followed([[]], there=False), [end])
        self.ran.lines.clear()
        self.assertEqual(self.followed([[b"x"]], held=True)[0], end)

    def test_a_refused_password_waits_its_time(self) -> None:
        self.pub.mkdir()
        self.private.mkdir(parents=True)
        hold = self.private / "en0.hold"
        hold.write_text("1012\nfailed: why\n")
        dot1x_port._held("en0")
        self.assertEqual((dot1x_port.state("en0"), self.clock, hold.exists()), ("failed: why", 1015, False))
        dot1x_port._held("en0")
        self.assertEqual(self.clock, 1015)
        hold.write_text("2000\nfailed: why\n")
        self.patch(
            (dot1x_port.time, "sleep", lambda s: in_turn(partial(self.sleep, s), partial(hold.unlink, missing_ok=True)))
        )
        dot1x_port._held("en0")  # a new password removes the file
        self.assertEqual(self.clock, 1020)


if __name__ == "__main__":
    unittest.main()
