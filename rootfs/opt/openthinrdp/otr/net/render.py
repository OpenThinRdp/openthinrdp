"""Settings to the text of the files of networkd and wpa_supplicant. No I/O."""

import ipaddress
from collections.abc import Iterable, Sequence

from .. import conf
from ..settings import values

WIRED_METRIC, WIFI_METRIC = 100, 600  # the cable is preferred, the Wi-Fi is the spare
WG = "otr-wg"
MARK = 51820  # the packets of the tunnel itself, and the routing table of a full tunnel
Section = tuple[str, Sequence[tuple[str, object]]]


def ini(*sections: Section) -> str:
    """A setting without a value leaves its line out, a section without lines goes whole."""
    out = []
    for name, lines in sections:
        if body := "".join(f"{key}={value}\n" for key, value in lines if value != ""):
            out.append(f"[{name}]\n{body}")
    return "\n".join(out)


def _number(settings: conf.Layers, key: str) -> str:
    """An address, a mask or a list of them; also as a version before 0.5.0 saved it."""
    return values.plain(settings.get(key))


def domain(settings: conf.Layers) -> str:
    found = settings.get("DOMAIN").lower()
    return found if "." in found else ""


def _addresses(settings: conf.Layers, fixed: bool, up: bool) -> tuple[str, str, str]:
    """(address, DNS servers, search domains) set on the adapter itself."""
    own = [d for d in (_number(settings, "DNS1"), _number(settings, "DNS2")) if d] if settings.get("DNS1") else []
    address = ""
    if fixed:
        prefix = ipaddress.ip_network("0.0.0.0/" + _number(settings, "NETMASK")).prefixlen
        address = f"{_number(settings, 'IPADDR')}/{prefix}"
    if not up:
        return address, "", ""
    # ~local: the names of an Active Directory domain ending in .local go to the DNS servers, not to mDNS
    return address, " ".join(own), " ".join(filter(None, (domain(settings) if own else "", "~local")))


def _dhcp4(settings: conf.Layers, metric: int) -> list[tuple[str, object]]:
    own = "no" if settings.get("DNS1") else "yes"  # DNS servers of the settings: none of the DHCP server
    return [
        ("ClientIdentifier", "mac"),
        ("RouteMetric", metric),
        ("UseMTU", "yes"),
        ("UseHostname", "no"),
        ("UseDNS", own),
        ("UseDomains", own),
        ("UseNTP", "no" if settings.get("NTP") else "yes"),
    ]


def _network(settings: conf.Layers, match: str, *, metric: int = 0, fixed: bool = False) -> str:
    """One .network file: by DHCP with a metric, with the fixed address of the settings, or only brought up."""
    dhcp, up = metric > 0, metric > 0 or fixed
    address, servers, search = _addresses(settings, fixed, up)
    return ini(
        ("Match", [("Name", match)]),
        ("Link", [("RequiredForOnline", "no")]),
        (
            "Network",
            [
                ("DHCP", "ipv4" if dhcp else "no"),
                ("LinkLocalAddressing", "ipv6"),
                ("IPv6AcceptRA", "yes" if up else "no"),
                ("IgnoreCarrierLoss", "3s"),
                ("Address", address),
                ("DNS", servers),
                ("Domains", search),
                # "~local" alone would keep every other name away from these servers: a link with a "~" domain is
                # asked for those only, unless it says it takes the rest too
                ("DNSDefaultRoute", "yes" if up else ""),
            ],
        ),
        ("DHCPv4", _dhcp4(settings, metric) if dhcp else []),
        ("IPv6AcceptRA", [("UseDNS", "no"), ("DHCPv6Client", "no"), ("Token", "prefixstable")] if up else []),
        (
            "Route",
            [("Gateway", _number(settings, "GATEWAY")), ("Metric", WIRED_METRIC)]
            if fixed and settings.get("GATEWAY")
            else [],
        ),
    )


def networks(settings: conf.Layers, fixed_nic: str) -> dict[str, str]:
    """name -> text. FIXED_NIC: the adapter a fixed address is for, "" for DHCP."""
    found = {"30-otr-wifi.network": _network(settings, "wl*", metric=WIFI_METRIC)}
    if fixed_nic:
        found["10-otr-fixed.network"] = _network(settings, fixed_nic, fixed=True)
    # with a fixed address the other adapters are only brought up: their cable is seen
    found["20-otr-wired.network"] = _network(settings, "en* eth*", metric=0 if fixed_nic else WIRED_METRIC)
    return found


def wpa(blocks: Iterable[Sequence[str]], *head: str) -> str:
    """A configuration of wpa_supplicant: HEAD lines, then a network per block."""
    return "".join(f"{line}\n" for line in head) + "".join(
        "network={\n" + "".join(f"\t{line}\n" for line in b) + "}\n" for b in blocks
    )


def psk_block(ssid: str, key: str) -> list[str]:
    """SSID in hex (hexed)."""
    return [f"ssid={ssid}", f"psk={key}", "key_mgmt=WPA-PSK", "ieee80211w=1"]


def hexed(text: str) -> str:
    """Any character is safe in hex."""
    return text.encode("utf-8", "surrogateescape").hex()


def wireguard(settings: conf.Layers, private_key: str, shared_key: str, endpoint: str) -> tuple[str, str]:
    """The .netdev and the .network of the tunnel. ENDPOINT is an address: networkd has no name to look up through the
    tunnel. Without VPN_ROUTES everything goes through it, but its own packets (marked) and the networks the device is
    on."""
    routes = [str(network) for network in values.routes(settings.get("VPN_ROUTES"))]
    full, dns = not routes, _number(settings, "VPN_DNS").split()
    netdev = ini(
        ("NetDev", [("Name", WG), ("Kind", "wireguard"), ("MTUBytes", 1420)]),
        ("WireGuard", [("PrivateKey", private_key), ("FirewallMark", MARK if full else "")]),
        (
            "WireGuardPeer",
            [
                ("PublicKey", settings.get("VPN_SERVER_KEY")),
                ("PresharedKey", shared_key),
                ("Endpoint", endpoint),
                ("AllowedIPs", ",".join(routes) or "0.0.0.0/0"),
                ("PersistentKeepalive", 25),
            ],
        ),
    )
    network: list[Section] = [
        ("Match", [("Name", WG)]),
        ("Link", [("RequiredForOnline", "no")]),
        (
            "Network",
            [
                ("Address", _number(settings, "VPN_ADDRESS")),
                ("DNS", " ".join(dns)),
                ("Domains", domain(settings) if dns else ""),
            ],
        ),
    ]
    network += [("Route", [("Destination", r)]) for r in routes]
    if full:
        network += [
            ("Route", [("Destination", "0.0.0.0/0"), ("Table", MARK)]),
            (
                "RoutingPolicyRule",
                [("Table", "main"), ("SuppressPrefixLength", "0"), ("Priority", 32764), ("Family", "ipv4")],
            ),
            (
                "RoutingPolicyRule",
                [
                    ("FirewallMark", MARK),
                    ("InvertRule", "yes"),
                    ("Table", MARK),
                    ("Priority", 32765),
                    ("Family", "ipv4"),
                ],
            ),
        ]
    return netdev, ini(*network)
