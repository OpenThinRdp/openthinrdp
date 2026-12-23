"""The status of the Wi-Fi."""

from .. import shell
from ..net import eap, wifi
from .about import Device


def _enterprise(d: Device) -> str:
    """ " (802.1X PEAP)" with what to warn about, "" for a network with a password."""
    if (security := d.settings.get("WIFI_SECURITY")) not in ("peap", "tls"):
        return ""
    warnings = "".join(f", {w}" for w in eap.warning(d.settings.get).splitlines())
    return f" (802.1X {security.upper()}{warnings})"


def _connected(wifi: str, link: str, enterprise: str) -> str:
    told = {key.strip(): value for key, _, value in (line.partition(": ") for line in link.splitlines())}
    address = " ".join(shell.output("ip", "-4", "-o", "addr", "show", "dev", wifi).split()[3:4])
    return f"connected to {told.get('SSID', '')}{enterprise}, signal {told.get('signal', '')}, IP {address}"


def wifi_status(d: Device) -> str:
    """The network, signal and address of the Wi-Fi, never its key."""
    if not (wifi := next(iter(d.network.wifi), "")):
        return "no adapter"
    enterprise = _enterprise(d)
    link = shell.output("iw", "dev", wifi, "link")
    if "Connected" in link:
        return _connected(wifi, link, enterprise)
    if d.settings.get("WIFI") != "on":
        return "off"
    missing = eap.missing(d.settings.get, d.settings.get("WIFI_SECURITY")) if enterprise else ""
    incomplete = f": 802.1X settings incomplete, {missing}" if missing else ""
    return f"on but NOT connected ({d.settings.get('WIFI_SSID')}){enterprise}{incomplete}"


def wifi_networks(d: Device) -> str:
    """The networks it knows, by name: the main one, the others of the settings, its own."""
    lists = (
        ("main", [d.settings.get("WIFI_SSID")]),
        ("settings", [d.settings.get(f"WIFI_SSID_{n}") for n in (2, 3, 4)]),
        ("device", wifi.known_names()),
    )
    return "; ".join(f"{kind}: {', '.join(filter(None, names))}" for kind, names in lists if any(names))
