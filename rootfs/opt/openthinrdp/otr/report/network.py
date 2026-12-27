"""The status of the Wi-Fi."""

from .. import files, net, shell
from ..net import eap, wifi, wifi_adapter
from ..settings import values
from .about import Facts


def _enterprise(facts: Facts) -> str:
    """ " (802.1X PEAP)" with what to warn about, "" for a network with a password."""
    if (security := facts.settings.get("WIFI_SECURITY")) not in ("peap", "tls"):
        return ""
    warnings = "".join(f", {w}" for w in files.lines(eap.warning(facts.settings)))
    return f" (802.1X {security.upper()}{warnings})"


def _connected(nic: str, link: str, enterprise: str) -> str:
    told = {key.strip(): value for key, _, value in (line.partition(": ") for line in files.lines(link))}
    name = wifi_adapter.shown_name(told.get("SSID", ""))
    return f"connected to {name}{enterprise}, signal {told.get('signal', '')}, IP {net.address(nic)}"


def wifi_status(facts: Facts) -> str:
    """The network, signal and address of the Wi-Fi, never its key."""
    if not (nic := next(iter(facts.network.wifi), "")):
        return "no adapter"
    enterprise = _enterprise(facts)
    if not (link := shell.output("iw", "dev", nic, "link")):
        return "not read: iw does not answer"  # not connected, it says so
    if "Connected" in link:
        return _connected(nic, link, enterprise)
    if facts.settings.get("WIFI") != "on":
        return "off"
    missing = eap.missing(facts.settings, facts.settings.get("WIFI_SECURITY")) if enterprise else ""
    incomplete = f": 802.1X settings incomplete, {missing}" if missing else ""
    return f"on but NOT connected ({facts.settings.get('WIFI_SSID')}){enterprise}{incomplete}"


def wifi_networks(facts: Facts) -> str:
    """The networks it knows, by name: the main one, the others of the settings, its own."""
    lists = (
        ("main", [facts.settings.get("WIFI_SSID")]),
        ("settings", [facts.settings.get(f"WIFI_SSID{n}") for n in values.WIFI_OTHERS]),
        ("device", wifi.known_names()),
    )
    return "; ".join(f"{kind}: {', '.join(filter(None, names))}" for kind, names in lists if any(names))
