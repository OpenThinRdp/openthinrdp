"""WireGuard: a .netdev and a .network of networkd. The private key is made on the device and never leaves it (a
secret), its public key goes to the report."""

import re
import shutil
import socket
import time
from pathlib import Path

from .. import conf, events, files, need, shell
from ..secret import Secret
from ..settings import values
from ..shell import run
from . import SYS, Refused, keep, switched
from .render import WG, domain, wireguard
from .tunnel import LOCK_WAIT, STATE, dns_off, dns_on, lock, say

NETDEV = Path("/run/systemd/network/40-otr-wg.netdev")  # in memory: it holds the keys
NETWORK = NETDEV.with_suffix(".network")
PRIVATE, SHARED = Secret("vpn-wg.key"), Secret("vpn-wg.psk")


def _linked() -> bool:
    return (SYS / WG).exists()


def _public(private: str) -> str:
    return run("wg", "pubkey", stdin=private + "\n").stdout.strip()


def public() -> str:
    """The key the server has to know, "" while there is none."""
    return _public(private) if (private := files.value(PRIVATE.path())) else ""


def _private_key() -> str:
    """Made the first time, only when there is none: the server knows this one."""
    if found := files.value(PRIVATE.path()):
        return found
    if PRIVATE.unreadable():
        return ""
    made = run("wg", "genkey").stdout.strip()
    if not made or not PRIVATE.keep(made + "\n"):
        return ""
    events.event(f"VPN: WireGuard key of this device made, public key {_public(made)}")
    return made


def _keys() -> tuple[str, str] | None:
    """The private key and the pre-shared one; None, and said, when one cannot be had now: what is up stays."""
    if not (private := _private_key()):
        say(f"wireguard: key {'not readable from the TPM' if PRIVATE.unreadable() else 'not made'}")
    elif SHARED.unreadable():  # without it the server would not answer
        say("wireguard: pre-shared key not readable from the TPM")
    else:
        return private, files.value(SHARED.path())
    return None


def _endpoint(server: str) -> str:
    """address:port of a "name[:port]", "" when the name is not found. IPv4 when it has one."""
    host, port = values.host_port(server, 51820)
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_DGRAM)
    except OSError:
        return ""
    family, *_, address = min(found, key=lambda one: one[0] != socket.AF_INET)
    return f"[{address[0]}]:{port}" if family == socket.AF_INET6 else f"{address[0]}:{port}"


def stop() -> None:
    if not (_linked() or NETDEV.exists()):
        return
    NETDEV.unlink(missing_ok=True)
    NETWORK.unlink(missing_ok=True)
    gone = not _linked() or shell.checked(run("ip", "link", "del", WG))
    taken = shell.checked(run("networkctl", "reload"))
    dns_off()
    if gone and taken:
        events.event("VPN: WireGuard tunnel down")


def start(settings: conf.Layers) -> None:
    server = settings.get("VPN_SERVER")
    if not (server and settings.get("VPN_SERVER_KEY") and settings.get("VPN_ADDRESS")):
        say("wireguard: VPN_SERVER, VPN_SERVER_KEY and VPN_ADDRESS are needed")
        stop()
        return
    # not in the image: installed the first time this VPN is chosen
    if not need.install("wireguard"):
        say("wireguard: wireguard-tools could not be installed (no Internet?)")
        return
    # a tunnel made by a version before this one stays as it is until the switch to networkd
    if not switched() and _linked() and not NETDEV.exists():
        return
    if not (keys := _keys()):
        return
    if not (endpoint := _endpoint(server)):
        say(f"wireguard: {server} not resolved (DNS)")
        return
    netdev, network = wireguard(settings, *keys, endpoint)
    changed = files.read(NETDEV) != netdev or not _linked()
    NETDEV.parent.mkdir(parents=True, exist_ok=True)
    # networkd does not change a device it has made: it is made again. Removed before the new files are written: cut
    # in between, they would look as wanted and the old device would stay
    if changed:
        run("ip", "link", "del", WG)
    files.write(NETDEV, netdev, 0o640)
    shutil.chown(NETDEV, group="systemd-network")
    files.write(NETWORK, network)
    if changed:
        events.event(f"VPN: WireGuard tunnel to {server} ({endpoint}), address {settings.get('VPN_ADDRESS')}")
    started = shell.checked(run("systemctl", "start", "systemd-networkd.service"))
    taken = started and shell.checked(run("networkctl", "reload"))
    say("wireguard: up" if taken else "wireguard: networkd did not take the tunnel")
    _names(settings)


def _names(settings: conf.Layers) -> None:
    """The DNS of the tunnel, where networkd does not set it."""
    if not switched():
        dns_on(WG, settings.get("VPN_DNS").split(), domain(settings))


def _handshake() -> int | None:
    """When the server last answered, 0 = never, None = wg did not say."""
    asked = run("wg", "show", WG, "latest-handshakes")
    if asked.returncode:
        return None
    found = asked.stdout.split()
    return int(found[1]) if len(found) > 1 else 0


def status(settings: conf.Layers) -> str:
    if not _linked():
        return files.value(STATE) or "wireguard: down"
    if (last := _handshake()) is None:
        return "wireguard: up, wg does not say when the server last answered"
    if not last:
        return f"wireguard: no answer from {settings.get('VPN_SERVER')} yet (is this device a peer of the server?)"
    kind = "post-quantum (pre-shared key)" if SHARED.read() else "classic key exchange (no pre-shared key)"
    return f"wireguard: up, last handshake {max(0, int(time.time()) - last)} s ago, {kind}"


def check(settings: conf.Layers) -> None:
    if not _linked():
        start(settings)
        return
    # silent for 3 minutes: the server's address may have changed (dynamic DNS)
    if (last := _handshake()) is not None and abs(time.time() - last) > 180:
        now = _endpoint(settings.get("VPN_SERVER"))
        if now and f"Endpoint={now}\n" not in (files.read(NETDEV) or ""):
            start(settings)
            events.event(f"VPN: WireGuard server now at {now}")
    _names(settings)


def psk(settings: conf.Layers, sent: str) -> str:
    """Mixed into every handshake it keeps the tunnel safe from a future quantum computer; the server must have the
    same."""
    key = "".join(sent.split("\n")[0].split())
    if not key:
        SHARED.forget()
        events.event("VPN: WireGuard pre-shared key taken away by the manager")
    elif re.fullmatch(values.WG_KEY, key):
        keep(SHARED, key + "\n")
        events.event("VPN: WireGuard pre-shared key received from the manager (post-quantum)")
    else:
        raise Refused("not a WireGuard key (44 characters of base64)")
    if settings.get("VPN") == "wireguard":
        with lock(LOCK_WAIT) as mine:
            if mine:
                start(settings)
            else:
                events.event("VPN: the tunnel is busy, the new pre-shared key counts from the next apply")
    return "psk"
