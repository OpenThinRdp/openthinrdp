"""The way to the computer: the network, the name Kerberos wants, the brokers in turn, Wake-on-LAN, the port, why it does not answer."""
import asyncio
import random
import re
import shutil
import socket
import time
from collections.abc import Sequence
from pathlib import Path

from . import conf, files, paths
from .events import event
from .settings import central, values

RDP_PORT = 3389
DNS_WAIT = 5            # seconds for one question: with the servers down the resolver's own limits are 20 s each
MAC = re.compile(r"([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}")
NET = Path("/sys/class/net")


def address(server: str) -> tuple[str, int]:
    """The host and the port of "name[:port]"."""
    host, port = values.split_port(server)
    return host, int(port) if port and port.isdigit() else RDP_PORT


async def output(*command: str, seconds: float = DNS_WAIT) -> str:
    """What a program prints; nothing when it is not there or takes too long."""
    try:
        process = await asyncio.create_subprocess_exec(*command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    except OSError:
        return ""
    try:
        out, _ = await asyncio.wait_for(process.communicate(), seconds)
    except TimeoutError:
        process.kill()
        await process.wait()
        return ""
    return out.decode(files.ENCODING, files.ERRORS)


async def addresses(name: str) -> list[str]:
    """The IPv4 addresses of a name."""
    try:
        async with asyncio.timeout(DNS_WAIT):
            found = await asyncio.get_running_loop().getaddrinfo(name, None, family=socket.AF_INET, type=socket.SOCK_STREAM)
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


async def port_state(host: str, port: int, seconds: float) -> str:
    """open, refused (a device is there) or silent."""
    try:
        async with asyncio.timeout(seconds):
            _, writer = await asyncio.open_connection(host, port)
    except ConnectionRefusedError:
        return "refused"
    except (OSError, UnicodeError):
        return "silent"
    writer.close()
    return "open"


async def still_there(host: str, port: int) -> bool:
    """Takes connections twice, 5 s apart: it is not shutting down or restarting."""
    for wait in (3, 5):
        await asyncio.sleep(wait)
        if await port_state(host, port, 3) != "open":
            return False
    return True


async def own_ip() -> str:
    """The first global IPv4 address of the device: what users and support look for."""
    words = (await output("ip", "-4", "-o", "addr", "show", "scope", "global")).split()
    return words[3].partition("/")[0] if len(words) > 3 else ""


async def network(settings: conf.Layers) -> str:
    """"" = there is one. Else what is below the missing address: cable, wifi (it is on its way) or none."""
    routes = (await output("ip", "-4", "route", "show", "default")).splitlines()
    # a route on an adapter without link (dhcpcd keeps it) is no network
    if any("linkdown" not in route for route in routes) and await own_ip():
        return ""
    adapters = list(NET.glob("*"))
    if any(a.name.startswith(("en", "eth")) and (files.read(a / "carrier") or "").strip() == "1" for a in adapters):
        return "cable"
    return "wifi" if settings.get("WIFI") == "on" and any(a.name.startswith("wl") for a in adapters) else "none"


async def krb_host(server: str) -> str:
    """The name to connect to with Kerberos. The ticket is for TERMSRV/<server name>, and a name shared by several servers (the alias of
    the brokers) or an address is nobody's: one of its addresses is picked and that server's own name used, when it leads back to it."""
    host, port = values.split_port(server)
    if found := await addresses(host):
        ip = random.choice(found)
        name = await name_of(ip)
        if name and ip in await addresses(name):
            return f"{name}:{port}" if port else name
    return server


def broker_for(attempt: int, main: str, fallback: Sequence[str]) -> str:
    """The first two on the main one, then the others in turn: one broken broker does not lock anybody out."""
    return main if attempt <= 2 or not fallback else fallback[(attempt - 3) % len(fallback)]


def hosts(settings: conf.Layers) -> list[str]:
    """The computers to choose from on the sign-in screen: only in a workgroup with more than the main one."""
    others = values.words(settings.get("CONNECTIONS"))
    if central.setup_kind(settings) != "workgroup" or not others:
        return []
    return list(dict.fromkeys([*values.words(settings.get("BROKER")), *others]))


def elsewhere(user: str) -> str:
    """"name (address)" of another thin client where the user has a session now, by the reports of the last 10 minutes; "" = none."""
    listed = paths.STATE / "sessions-elsewhere"
    try:
        if time.time() - listed.stat().st_mtime > 900:       # the management folder is out of reach: the list says nothing
            return ""
    except OSError:
        return ""
    short = user.lower().rpartition("\\")[2].partition("@")[0]
    for line in (files.read(listed) or "").splitlines():
        who, host, ip = [*line.split("|"), "", ""][:3]
        if who == short:
            return f"{host} ({ip})" if ip else host
    return ""


def wake_mac(settings: conf.Layers, host: str) -> str:
    """WAKE_MAC for the main computer, else the one learnt for this one."""
    mac = settings.get("WAKE_MAC") if host == settings.get("BROKER") else ""
    if not mac and "/" not in host:             # the name rule of remember.sh, which writes the file
        mac = (files.read(paths.STATE / "wake" / host) or "").strip()
    if mac and not MAC.fullmatch(mac):
        event(f"Wake-on-LAN: '{mac}' is not a MAC address, nothing sent")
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
    return " via " in await output("ip", "route", "get", ip)


async def learnable_mac(ip: str) -> str:
    """The MAC address of a computer on this network (not behind a router), for Wake-on-LAN."""
    if await _routed(ip):
        return ""
    words = (await output("ip", "neigh", "show", ip)).split()
    return words[words.index("lladdr") + 1] if "lladdr" in words[:-1] else ""


async def diagnose(server: str) -> str:
    """Why the computer cannot be reached, from what this device sees itself, in a few seconds:
    name         its name is not found
    off          nothing answers at that address on this network
    rdp-off      something answers there, not on its Remote Desktop port
    far          on another network, and its port does not answer
    rdp-answers  the port answers: the cause is further on"""
    host, port = address(server)
    found = [host] if values.is_ip(host) else await addresses(host)
    if not found:
        return "name"
    state = await port_state(found[0], port, 3)
    if state != "silent":
        return "rdp-answers" if state == "open" else "rdp-off"
    if not await _routed(found[0]):
        return await _neighbour(found[0], port)
    pinged = shutil.which("ping") and "bytes from" in await output("ping", "-c1", "-W2", found[0])
    return "rdp-off" if pinged else "far"


async def _neighbour(ip: str, port: int) -> str:
    """On this network ARP tells whether a device is there, whatever its firewall does; an entry left from before is probed again."""
    end = asyncio.get_running_loop().time() + 8
    tries = 0
    while tries < 16 and asyncio.get_running_loop().time() < end:
        tries += 1
        state = (await output("ip", "neigh", "show", ip)).split()[-1:]
        if state in (["REACHABLE"], ["PERMANENT"]):
            return "rdp-off"
        if state in ([], ["FAILED"]) and tries >= 3:
            break
        await port_state(ip, port, 1)
        await asyncio.sleep(0.5)
    return "off"


async def card_kerberos(settings: conf.Layers, run: Path) -> bool:
    """The Kerberos configuration of a sign-in with a certificate, in the kiosk's folder RUN. False = not possible, said in the events.
    The reply may name the user's realm in its own way (canonicalize), and the broker sends the user of the virtual machine with the
    NetBIOS name, for which FreeRDP asks a ticket: that realm is the same domain."""
    domain = settings.get("DOMAIN")
    authorities = "".join(files.read(f) or "" for f in sorted((paths.ETC / "ca").glob("*.crt")))
    if "." not in domain:
        return _impossible("no domain (DOMAIN) set")
    if "BEGIN CERTIFICATE" not in authorities:
        return _impossible("no authority certificate on the device (ca\\ of the management folder): the domain controller cannot be checked")
    # MIT Kerberos accepts the certificate of a domain controller by its DNS name; every one registers an address of the domain name
    kdcs = settings.get("SIGNIN_KDCS").split() or sorted({n for ip in await addresses(domain) if (n := await name_of(ip))})
    if not kdcs:
        return _impossible(f"no domain controller found for {domain} (SIGNIN_KDCS)")
    realm = domain.upper()
    netbios = (settings.get("SIGNIN_NETBIOS") or domain.partition(".")[0]).upper()
    anchors = run / "signin-ca.pem"
    lines = ["[libdefaults]", f" default_realm = {realm}", " dns_lookup_kdc = true", " canonicalize = true", f" pkinit_anchors = FILE:{anchors}"]
    lines += [f" pkinit_kdc_hostname = {kdc}" for kdc in kdcs]
    if netbios != realm:
        lines += ["[realms]", f" {netbios} = {{", *(f"  kdc = {kdc}" for kdc in kdcs), " }"]
    files.write(anchors, authorities, 0o600)
    files.write(run / "krb5-signin.conf", "".join(f"{line}\n" for line in lines), 0o600)
    return True


def _impossible(why: str) -> bool:
    event(f"sign-in with a certificate: {why}")
    return False
