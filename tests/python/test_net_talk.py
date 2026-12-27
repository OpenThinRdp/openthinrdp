"""802.1X on one adapter, line by line and second by second; the files of networkd and wpa_supplicant word for word."""

import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from otr.net import dot1x_port, eap, render
from recorder import Commands, settings


class Room(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.pub, self.private, self.sys = self.room / "pub", self.room / "run/private", self.room / "sys"
        self.said: list[str] = []
        self.renewed: list[str] = []
        self.ran = Commands()
        self.clock = 1000.0
        self.patch(
            (dot1x_port, "PUB", self.pub),
            (dot1x_port, "PRIVATE", self.private),
            (dot1x_port, "SYS", self.sys),
            (dot1x_port.events, "event", self.said.append),
            (dot1x_port, "renew", self.renewed.append),
            (dot1x_port, "run", self.ran),
            (dot1x_port.time, "monotonic", lambda: self.clock),
            (dot1x_port.time, "sleep", self.sleep),
        )

    def patch(self, *replaced: tuple[object, str, object]) -> None:
        fakes.patch_all(self, replaced)

    def sleep(self, seconds: float) -> None:
        self.clock += seconds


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
        self.patch((dot1x_port.time, "sleep", lambda s: (self.sleep(s), hold.unlink(missing_ok=True))))
        dot1x_port._held("en0")  # a new password removes the file
        self.assertEqual(self.clock, 1020)


class Supervised(Room):
    def setUp(self) -> None:
        super().setUp()
        (self.sys / "en0").mkdir(parents=True)
        self.wanted: list[tuple[str, str] | None] = []
        self.commands: list[list[str]] = []
        self.states: list[str] = []
        self.held: list[str] = []
        self.ends: list[dict[str, Any]] = []
        self.cabled = True
        self.clocks: list[float] = []
        self.patch(
            (dot1x_port.conf, "for_a_program", lambda: None if self.wanted[0] is None else settings({"DOT1X": "peap"})),
            (dot1x_port, "wanted", lambda _: self.wanted.pop(0)),
            (dot1x_port, "carrier", lambda _: self.cabled),
            (dot1x_port, "_held", self.held.append),
            (dot1x_port, "_follow", self.follow),
            (dot1x_port.subprocess, "Popen", self.popen),
        )

    def popen(self, command: list[str], **_: object) -> mock.MagicMock:
        self.commands.append(command)
        return mock.MagicMock()

    def follow(self, port: dot1x_port.Port, _: object) -> None:
        self.states.append(dot1x_port.state("en0"))
        for name, value in self.ends.pop(0).items():
            setattr(port, name, value)
        self.states.append(f"early {port.early}")
        self.clocks.append(self.clock)

    def test_started_again_until_off(self) -> None:
        self.wanted = [("run", "conf one"), ("run", "conf two"), ("off", "")]
        self.ends = [{"early": 2}, {"held": True}]
        dot1x_port.supervise("en0")
        conf = self.private / "en0.conf"
        self.assertEqual(self.commands[0], ["wpa_supplicant", "-D", "wired", "-i", "en0", "-c", str(conf)])
        self.assertEqual((conf.read_text(), stat.S_IMODE(conf.stat().st_mode)), ("conf two", 0o600))
        sig = self.private / "en0.sig"
        self.assertEqual(sig.read_text(), dot1x_port.signature(("run", "conf two")))
        self.assertEqual(stat.S_IMODE(sig.stat().st_mode), 0o600)
        self.assertEqual(self.held, ["en0", "en0"])
        self.assertEqual(self.states, ["authenticating", "early 2", "authenticating", "early 2"])
        self.assertEqual((self.clocks, self.clock), ([1000, 1005], 1005))  # ended by itself the first time only
        self.assertFalse((self.pub / "en0").exists())

    def test_incomplete_is_said_once_and_left(self) -> None:
        for _ in range(2):
            self.wanted = [("incomplete", "no CA")]
            dot1x_port.supervise("en0")
            self.assertEqual(len(self.said), 1)
        self.assertEqual(dot1x_port.state("en0"), "incomplete: no CA")
        said = "802.1X: settings incomplete on en0: no CA (the network without 802.1X)"
        self.assertEqual((self.said, self.commands), ([said], []))

    def test_no_link_and_an_adapter_gone(self) -> None:
        self.cabled = False
        self.wanted = [("run", "c")]
        self.ends = [{}]
        self.patch((dot1x_port, "_follow", lambda *a: (self.follow(*a), (self.sys / "en0").rmdir())))
        dot1x_port.supervise("en0")
        self.assertEqual((self.states[0], self.clock, (self.pub / "en0").exists()), ("no link", 1000, False))

    def test_settings_not_read_leave_the_port(self) -> None:
        self.wanted = [None]
        self.patch((dot1x_port.time, "sleep", lambda s: (self.sleep(s), (self.sys / "en0").rmdir())))
        dot1x_port.supervise("en0")
        self.assertEqual((self.clock, self.commands), (1005, []))


class Eap(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.password = mock.Mock(**{"read.return_value": "s\nrest", "unreadable.return_value": False})
        self.subject = "subject=\n    O=x\n    CN=pc 1\n"
        fakes.patch_all(
            self,
            (
                (eap, "CERT", self.room / "client.crt"),
                (eap, "KEY", self.room / "client.key"),
                (eap, "SYSTEM_CA", str(self.room / "system.crt")),
                (eap, "EAP_PASSWORD", self.password),
                (eap.paths, "ETC", self.room),
                (eap, "run", lambda *_: mock.Mock(stdout=self.subject)),
            ),
        )
        (self.room / "system.crt").write_text("ca")

    def test_who_and_which_authority(self) -> None:
        for name in ("", "system"):
            self.assertEqual(eap.ca_file(settings({"EAP_CA": name})), str(self.room / "system.crt"))
        self.assertEqual(eap.ca_file(settings({"EAP_CA": "c.crt"})), str(self.room / "ca/c.crt"))
        (self.room / "client.crt").write_text("x")
        self.assertEqual(eap.identity(settings({"EAP_IDENTITY": "me"}), "tls"), "me")
        self.assertEqual(eap.identity(settings({}), "tls"), "pc 1")
        self.assertEqual(eap.identity(settings({}), "peap"), "")
        self.subject = "none"
        self.assertEqual(eap.identity(settings({}), "tls"), "")
        (self.room / "client.crt").unlink()
        self.subject = "CN=x"
        self.assertEqual(eap.identity(settings({}), "tls"), "")

    def test_what_peap_lacks(self) -> None:
        lacks = lambda **values: eap.missing(settings(values), "peap")
        self.assertIn("CA c.crt not found", lacks(EAP_CA="c.crt"))
        self.assertEqual(lacks(), "no identity (EAP_IDENTITY)")
        self.assertEqual(lacks(EAP_IDENTITY="me"), "")
        self.password.read.return_value = None
        self.assertIn("no password", lacks(EAP_IDENTITY="me"))
        self.password.unreadable.return_value = True
        self.assertEqual(lacks(EAP_IDENTITY="me"), "password not readable from the TPM")

    def test_what_tls_lacks(self) -> None:
        lacks = lambda: eap.missing(settings({}), "tls")
        for name in ("client.crt", "client.key"):
            self.assertIn("no client certificate", lacks())
            (self.room / name).write_text("x")
        self.assertEqual(lacks(), "")
        self.subject = ""
        self.assertIn("no identity", lacks())

    def test_the_server_not_checked_by_name_is_warned(self) -> None:
        self.assertEqual(eap.warning(settings({"EAP_SERVER_NAME": "r"})), "")
        self.assertIn("signed by EAP_CA (system)", eap.warning(settings({"EAP_CA": "system"})))

    def test_the_lines_of_the_supplicant(self) -> None:
        both = {"EAP_IDENTITY": "D\\me", "EAP_ANONYMOUS": "anon", "EAP_SERVER_NAME": "a.test b.test"}
        common = [f'ca_cert="{self.room / "system.crt"}"', 'domain_suffix_match="a.test;b.test"']
        head = ['identity="D\\me"', 'anonymous_identity="anon"']
        self.assertEqual(
            eap.block(settings(both), "peap"),
            ["eap=PEAP", *head, *common, f"password={b's'.hex()}", 'phase2="auth=MSCHAPV2"'],
        )
        keys = [f'client_cert="{self.room / "client.crt"}"', f'private_key="{self.room / "client.key"}"']
        self.assertEqual(eap.block(settings(both), "tls"), ["eap=TLS", *head, *common, *keys])
        odd = eap.block(settings({"EAP_IDENTITY": 'a"b'}), "tls")
        self.assertEqual(odd[1:3], [f"identity={b'a"b'.hex()}", common[0]])


class Files(unittest.TestCase):
    """What networkd reads, whole."""

    def wired(self, dhcp: str, metric: int = 100, extra: str = "UseDNS=yes\nUseDomains=yes\nUseNTP=yes\n") -> str:
        head = "[Match]\nName=en* eth*\n\n[Link]\nRequiredForOnline=no\n\n[Network]\n"
        ra = "UseDNS=no\nDHCPv6Client=no\nToken=prefixstable\n"
        return (
            f"{head}DHCP={dhcp}\nLinkLocalAddressing=ipv6\nIPv6AcceptRA=yes\nIgnoreCarrierLoss=3s\nDomains=~local\n\n"
            f"[DHCPv4]\nClientIdentifier=mac\nRouteMetric={metric}\nUseMTU=yes\nUseHostname=no\n{extra}\n"
            f"[IPv6AcceptRA]\n{ra}"
        )

    def test_by_dhcp(self) -> None:
        found = render.networks(settings({}), "")
        self.assertEqual(sorted(found), ["20-otr-wired.network", "30-otr-wifi.network"])
        self.assertEqual(found["20-otr-wired.network"], self.wired("ipv4"))
        wifi = self.wired("ipv4", 600).replace("Name=en* eth*", "Name=wl*")
        self.assertEqual(found["30-otr-wifi.network"], wifi)
        own = render.networks(settings({"NTP": "n"}), "")["20-otr-wired.network"]
        self.assertIn("UseDNS=yes\nUseDomains=yes\nUseNTP=no\n", own)

    def test_a_fixed_address_and_dns_of_the_settings(self) -> None:
        values = {"IPADDR": "192.0.2.9", "NETMASK": "255.255.255.0", "GATEWAY": "192.0.2.1", "DOMAIN": "Ex.Test"}
        found = render.networks(settings({**values, "DNS1": "192.0.2.2", "DNS2": "192.0.2.3"}), "enp1s0")
        head = "[Match]\nName=enp1s0\n\n[Link]\nRequiredForOnline=no\n\n[Network]\nDHCP=no\nLinkLocalAddressing=ipv6\n"
        network = "IPv6AcceptRA=yes\nIgnoreCarrierLoss=3s\nAddress=192.0.2.9/24\nDNS=192.0.2.2 192.0.2.3\n"
        tail = "Domains=ex.test ~local\n\n[IPv6AcceptRA]\nUseDNS=no\nDHCPv6Client=no\nToken=prefixstable\n\n[Route]\n"
        self.assertEqual(found["10-otr-fixed.network"], head + network + tail + "Gateway=192.0.2.1\nMetric=100\n")
        brought_up = "[Match]\nName=en* eth*\n\n[Link]\nRequiredForOnline=no\n\n[Network]\nDHCP=no\n"
        self.assertEqual(
            found["20-otr-wired.network"],
            brought_up + "LinkLocalAddressing=ipv6\nIPv6AcceptRA=no\nIgnoreCarrierLoss=3s\n",
        )
        self.assertIn("UseDNS=no\nUseDomains=no\n", found["30-otr-wifi.network"])
        alone = render.networks(settings(values), "enp1s0")["10-otr-fixed.network"]
        self.assertNotIn("\nDNS=", alone)
        self.assertIn("Domains=~local\n", alone)
        del values["GATEWAY"]
        self.assertNotIn("[Route]", render.networks(settings(values), "enp1s0")["10-otr-fixed.network"])

    def test_the_tunnel_of_some_networks(self) -> None:
        values = {"VPN_SERVER_KEY": "PUB", "VPN_ADDRESS": "10.9.0.2/32", "VPN_ROUTES": "10.1.0.0/16 10.2.0.0/16"}
        netdev, network = render.wireguard(settings(values), "PRIV", "PSK", "192.0.2.1:51820")
        self.assertEqual(
            netdev,
            "[NetDev]\nName=otr-wg\nKind=wireguard\nMTUBytes=1420\n\n[WireGuard]\nPrivateKey=PRIV\n\n[WireGuardPeer]\n"
            "PublicKey=PUB\nPresharedKey=PSK\nEndpoint=192.0.2.1:51820\nAllowedIPs=10.1.0.0/16,10.2.0.0/16\n"
            "PersistentKeepalive=25\n",
        )
        head = "[Match]\nName=otr-wg\n\n[Link]\nRequiredForOnline=no\n\n[Network]\nAddress=10.9.0.2/32\n"
        routes = "\n[Route]\nDestination=10.1.0.0/16\n\n[Route]\nDestination=10.2.0.0/16\n"
        self.assertEqual(network, head + routes)

    def test_the_tunnel_of_everything(self) -> None:
        values = {"VPN_ADDRESS": "10.9.0.2/32", "VPN_DNS": "10.0.0.1 10.0.0.2", "DOMAIN": "ex.test"}
        netdev, network = render.wireguard(settings(values), "PRIV", "", "e:1")
        self.assertIn("PrivateKey=PRIV\nFirewallMark=51820\n", netdev)
        self.assertIn("AllowedIPs=0.0.0.0/0\n", netdev)
        self.assertNotIn("PresharedKey", netdev)
        self.assertEqual(
            network.partition("[Network]\n")[2],
            "Address=10.9.0.2/32\nDNS=10.0.0.1 10.0.0.2\nDomains=ex.test\n\n"
            "[Route]\nDestination=0.0.0.0/0\nTable=51820\n\n"
            "[RoutingPolicyRule]\nTable=main\nSuppressPrefixLength=0\nPriority=32764\nFamily=ipv4\n\n"
            "[RoutingPolicyRule]\nFirewallMark=51820\nInvertRule=yes\nTable=51820\nPriority=32765\nFamily=ipv4\n",
        )


if __name__ == "__main__":
    unittest.main()
