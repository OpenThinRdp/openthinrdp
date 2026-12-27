"""The text of the files of networkd and wpa_supplicant for each set of settings."""

import unittest
from typing import ClassVar

from fakes import layers
from otr.net import render

DHCP = {"NETMODE": "dhcp", "NETMASK": "255.255.255.0"}
FIXED = {
    "NETMODE": "static",
    "IPADDR": "192.0.2.5",
    "NETMASK": "255.255.254.0",
    "GATEWAY": "192.0.2.1",
    "DNS1": "192.0.2.53",
    "DNS2": "192.0.2.54",
    "DOMAIN": "Example.TEST",
    "NTP": "ntp.example.test",
}


def lines(text: str) -> set[str]:
    return set(text.split("\n"))


class Networks(unittest.TestCase):
    def test_dhcp(self) -> None:
        made = render.networks(layers(**DHCP), "")
        self.assertEqual(sorted(made), ["20-otr-wired.network", "30-otr-wifi.network"])
        wired, wifi = lines(made["20-otr-wired.network"]), lines(made["30-otr-wifi.network"])
        self.assertLessEqual(
            {
                "Name=en* eth*",
                "DHCP=ipv4",
                "RouteMetric=100",
                "RequiredForOnline=no",
                "UseDNS=yes",
                "UseNTP=yes",
                "Domains=~local",
                "ClientIdentifier=mac",
            },
            wired,
        )
        self.assertLessEqual({"Name=wl*", "RouteMetric=600"}, wifi)

    def test_names_outside_local_are_still_asked_to_the_servers(self) -> None:
        for made in (render.networks(layers(**DHCP), ""), render.networks(layers(**FIXED), "enp1s0")):
            for name, text in made.items():
                self.assertEqual("Domains=" in text, "DNSDefaultRoute=yes" in lines(text), name)

    def test_addresses_saved_with_zeros_in_front(self) -> None:
        zeros = FIXED | {"IPADDR": "192.000.002.005", "NETMASK": "255.255.254.000", "DNS1": "192.000.002.053"}
        fixed = lines(render.networks(layers(**zeros), "enp1s0")["10-otr-fixed.network"])
        self.assertLessEqual({"Address=192.0.2.5/23", "DNS=192.0.2.53 192.0.2.54"}, fixed)

    def test_fixed_address_and_servers_of_the_settings(self) -> None:
        made = render.networks(layers(**FIXED), "enp1s0")
        self.assertLessEqual(
            {
                "Name=enp1s0",
                "DHCP=no",
                "Address=192.0.2.5/23",
                "DNS=192.0.2.53 192.0.2.54",
                "Domains=example.test ~local",
                "Gateway=192.0.2.1",
                "Metric=100",
            },
            lines(made["10-otr-fixed.network"]),
        )
        other = made["20-otr-wired.network"]
        self.assertNotIn("Address=", other)
        self.assertNotIn("[DHCPv4]", other)
        self.assertLessEqual({"UseDNS=no", "UseDomains=no", "UseNTP=no"}, lines(made["30-otr-wifi.network"]))


class Wireless(unittest.TestCase):
    def test_file(self) -> None:
        text = render.wpa([render.psk_block('"Office"', "ab" * 32)], "ctrl_interface=/run/wpa_supplicant", "country=IT")
        self.assertEqual(
            text,
            'ctrl_interface=/run/wpa_supplicant\ncountry=IT\nnetwork={\n\tssid="Office"\n\tpsk='
            + "ab" * 32
            + "\n\tkey_mgmt=WPA-PSK\n\tieee80211w=1\n}\n",
        )


class Tunnel(unittest.TestCase):
    SET: ClassVar[dict[str, str]] = {
        "VPN_SERVER_KEY": "K=",
        "VPN_ADDRESS": "10.8.0.2/24",
        "VPN_DNS": "10.8.0.1",
        "DOMAIN": "example.test",
    }

    def test_some_networks(self) -> None:
        settings = {**self.SET, "VPN_ROUTES": "10.1.0.0/16, 10.2.0.0/16"}
        netdev, network = render.wireguard(layers(**settings), "PRIV", "", "198.51.100.1:51820")
        self.assertLessEqual(
            {"PrivateKey=PRIV", "Endpoint=198.51.100.1:51820", "AllowedIPs=10.1.0.0/16,10.2.0.0/16"}, lines(netdev)
        )
        self.assertNotIn("FirewallMark", netdev)
        self.assertNotIn("PresharedKey", netdev)
        self.assertLessEqual(
            {"Destination=10.1.0.0/16", "Destination=10.2.0.0/16", "DNS=10.8.0.1", "Domains=example.test"},
            lines(network),
        )
        self.assertNotIn("RoutingPolicyRule", network)

    def test_everything(self) -> None:
        netdev, network = render.wireguard(layers(**self.SET), "PRIV", "PSK", "198.51.100.1:51820")
        self.assertLessEqual({"FirewallMark=51820", "AllowedIPs=0.0.0.0/0", "PresharedKey=PSK"}, lines(netdev))
        self.assertLessEqual(
            {"Destination=0.0.0.0/0", "Table=51820", "SuppressPrefixLength=0", "InvertRule=yes"}, lines(network)
        )


if __name__ == "__main__":
    unittest.main()
