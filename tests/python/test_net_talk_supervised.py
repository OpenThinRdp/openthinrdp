"""802.1X on one adapter, line by line and second by second; the files of networkd and wpa_supplicant word for word."""

import stat
import tempfile
import unittest
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from net_talk_room import Room
from otr.net import dot1x_port, eap, render
from recorder import in_turn, settings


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
        self.patch((dot1x_port, "_follow", lambda *a: in_turn(partial(self.follow, *a), (self.sys / "en0").rmdir)))
        dot1x_port.supervise("en0")
        self.assertEqual((self.states[0], self.clock, (self.pub / "en0").exists()), ("no link", 1000, False))

    def test_settings_not_read_leave_the_port(self) -> None:
        self.wanted = [None]
        self.patch((dot1x_port.time, "sleep", lambda s: in_turn(partial(self.sleep, s), (self.sys / "en0").rmdir)))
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
        lacks: Callable[..., str] = lambda **values: eap.missing(settings(values), "peap")
        self.assertIn("CA c.crt not found", lacks(EAP_CA="c.crt"))
        self.assertEqual(lacks(), "no identity (EAP_IDENTITY)")
        self.assertEqual(lacks(EAP_IDENTITY="me"), "")
        self.password.read.return_value = None
        self.assertIn("no password", lacks(EAP_IDENTITY="me"))
        self.password.unreadable.return_value = True
        self.assertEqual(lacks(EAP_IDENTITY="me"), "password not readable from the TPM")

    def test_what_tls_lacks(self) -> None:
        lacks: Callable[..., str] = lambda: eap.missing(settings({}), "tls")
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
            f"{head}DHCP={dhcp}\nLinkLocalAddressing=ipv6\nIPv6AcceptRA=yes\nIgnoreCarrierLoss=3s\nDomains=~local\n"
            "DNSDefaultRoute=yes\n\n"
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
        tail = "Domains=ex.test ~local\nDNSDefaultRoute=yes\n\n"
        tail += "[IPv6AcceptRA]\nUseDNS=no\nDHCPv6Client=no\nToken=prefixstable\n\n[Route]\n"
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
