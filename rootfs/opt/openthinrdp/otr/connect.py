"""The way to the computer: the network, the name Kerberos wants, the brokers in turn, Wake-on-LAN, the port, why it
does not answer."""

import asyncio
import random
import re
import shutil
import socket
from collections.abc import Sequence

from . import conf, events, files, hardware, net, proxy, remember, shell
from .net import ports, render
from .settings import central, values

DNS_WAIT = 5  # seconds for one question: with the servers down the resolver's own limits are 20 s each
MAC = re.compile(values.MAC)


async def addresses(name: str) -> list[str]:
    """The IPv4 addresses of a name."""
    try:
        async with asyncio.timeout(DNS_WAIT):
            found = await asyncio.get_running_loop().getaddrinfo(
                name, None, family=socket.AF_INET, type=socket.SOCK_STREAM
            )
    except (OSError, UnicodeError):
        return []
    return sorted({str(entry[4][0]) for entry in found})


async def name_of(ip: str) -> str:
    """The full name the address leads back to; "" when there is none."""
    try:
        async with asyncio.timeout(DNS_WAIT):
            name, _ = await asyncio.get_running_loop().getnameinfo((ip, 0), socket.NI_NAMEREQD)
    except OSError:
        return ""
    return name if "." in name else ""


async def still_there(host: str, port: int) -> bool:
    """Takes connections twice, 5 s apart: it is not shutting down or restarting."""
    for wait in (3, 5):
        await asyncio.sleep(wait)
        if await ports.state(host, port, 3) != "open":
            return False
    return True


async def own_ip() -> str:
    """The first global IPv4 address of the device: what users and support look for."""
    return await asyncio.to_thread(net.ip)


async def lacking(settings: conf.Layers) -> str:
    """What the network lacks: "" = nothing. Else what is below the missing address: cable, wifi (it is on its way) or
    none."""
    routes = files.lines(await shell.answer("ip", "-4", "route", "show", "default"))
    # a route on an adapter without link (dhcpcd keeps it) is no network
    if any("linkdown" not in route for route in routes) and await own_ip():
        return ""
    found = hardware.network()
    if any(net.carrier(nic) for nic in found.wired):
        return "cable"
    return "wifi" if settings.get("WIFI") == "on" and found.wifi else "none"


async def krb_host(server: str) -> str:
    """The name to connect to with Kerberos. The ticket is for TERMSRV/<server name>, and a name shared by several
    servers (the alias of the brokers) or an address is nobody's: one of its addresses is picked and that server's own
    name used, when it leads back to it."""
    host, port = values.split_port(server)
    if found := await addresses(host):
        ip = random.choice(found)
        name = await name_of(ip)
        if name and ip in await addresses(name):
            return f"{name}:{port}" if port else name
    return server


def broker_for(attempt: int, main: str, fallback: Sequence[str], avoid: Sequence[str] = ()) -> str:
    """The first two on the main one, then the others in turn: one broken broker does not lock anybody out. Those to
    AVOID are left out while another is there."""
    chosen = main if attempt <= 2 or not fallback else fallback[(attempt - 3) % len(fallback)]
    if chosen not in avoid:
        return chosen
    return next((broker for broker in (main, *fallback) if broker not in avoid), chosen)


def via_gateway(settings: conf.Layers, computer: str = "") -> bool:
    """Through an RD Gateway, or the proxy (RDP_PROXY): COMPUTER (else BROKER) cannot be asked from here. With the
    gateway usage "detect" it may be reached directly, as in the office."""
    if proxy.rdp(settings, computer or settings.get("BROKER")):
        return True
    return bool(settings.get("RDP_GATEWAY")) and settings.get("RDP_GATEWAY_USE") != "detect"


async def tunnel_up(settings: conf.Layers) -> bool:
    """The device of the VPN's tunnel has its address (true with no VPN): what an account that is not root sees."""
    kind = settings.get("VPN")
    device = {"wireguard": render.WG, "tailscale": "tailscale0", "openvpn": "tun"}.get(kind)
    if not device:
        return True
    lines = files.lines(await shell.answer("ip", "-4", "-o", "addr", "show"))
    names = [words[1] for line in lines if len(words := line.split()) > 2]
    return any(name.startswith(device) for name in names)


def hosts(settings: conf.Layers) -> list[str]:
    """The computers to choose from on the sign-in screen: only in a workgroup with more than the main one."""
    others = values.words(settings.get("CONNECTIONS"))
    if central.setup_kind(settings) != "workgroup" or not others:
        return []
    return list(dict.fromkeys([*values.words(settings.get("BROKER")), *others]))


def wake_mac(settings: conf.Layers, host: str) -> str:
    """WAKE_MAC for the main computer, else the one learnt for this one."""
    mac = settings.get("WAKE_MAC") if host == settings.get("BROKER") else ""
    if not mac and (learnt := remember.wake_file(host)):
        mac = files.value(learnt)
    if mac and not MAC.fullmatch(mac):
        events.event(f"Wake-on-LAN: '{mac}' is not a MAC address, nothing sent")
        return ""
    return mac


def magic(mac: str) -> bool:
    """The packet that wakes the computer, to every device of the network."""
    packet = b"\xff" * 6 + bytes.fromhex(mac.replace(":", "")) * 16
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            for port in (9, 7):
                s.sendto(packet, ("255.255.255.255", port))
    except OSError:
        return False
    return True


async def _routed(ip: str) -> bool:
    return " via " in await shell.answer("ip", "route", "get", ip)


async def learnable_mac(ip: str) -> str:
    """The MAC address of a computer on this network (not behind a router), for Wake-on-LAN."""
    if await _routed(ip):
        return ""
    words = (await shell.answer("ip", "neigh", "show", ip)).split()
    return words[words.index("lladdr") + 1] if "lladdr" in words[:-1] else ""


async def diagnose(server: str) -> str:
    """Why the computer cannot be reached, from what this device sees itself, in a few seconds:
    name         its name is not found
    off          nothing answers at that address on this network
    rdp-off      something answers there, not on its Remote Desktop port
    far          on another network, and its port does not answer
    rdp-answers  the port answers: the cause is further on"""
    host, port = values.host_port(server)
    found = [host] if values.is_ip(host) else await addresses(host)
    if not found:
        return "name"
    state = await ports.state(found[0], port, 3)
    if state != "silent":
        return "rdp-answers" if state == "open" else "rdp-off"
    if not await _routed(found[0]):
        return await _neighbour(found[0], port)
    pinged = shutil.which("ping") and "bytes from" in await shell.answer("ping", "-c1", "-W2", found[0])
    return "rdp-off" if pinged else "far"


async def _neighbour(ip: str, port: int) -> str:
    """On this network ARP tells whether a device is there, whatever its firewall does; an entry left from before is
    probed again."""
    end = asyncio.get_running_loop().time() + 8
    tries = 0
    while asyncio.get_running_loop().time() < end:
        tries += 1
        state = (await shell.answer("ip", "neigh", "show", ip)).split()[-1:]
        if state in (["REACHABLE"], ["PERMANENT"]):
            return "rdp-off"
        if state in ([], ["FAILED"]) and tries >= 3:
            break
        await ports.state(ip, port, 1)
        await asyncio.sleep(0.5)
    return "off"
