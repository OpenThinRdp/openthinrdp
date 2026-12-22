"""What the device is connected to and how: the lines of the diagnostics page and the status line of the settings.

The labels of the diagnostics stay in English in every language: the support reads them over the phone and in the bundle.
"""
import socket
import time
from pathlib import Path
from typing import TYPE_CHECKING

from .. import conf, connect, files, paths
from ..settings import central, values
from . import network

if TYPE_CHECKING:
    from .state import Kiosk

RESOLVERS = Path("/etc/resolv.conf")


async def route() -> tuple[str, str]:
    """The network adapter in use (else the first one there is) and its gateway."""
    words = (await connect.output("ip", "-4", "route", "show", "default")).split()
    said = dict(zip(words, words[1:]))
    nic = said.get("dev") or next((n.name for n in sorted(connect.NET.glob("*")) if n.name.startswith(("en", "eth", "wl"))), "")
    return nic, said.get("via", "")


def mac(nic: str) -> str:
    return (files.read(connect.NET / nic / "address") or "").strip() if nic else ""


async def _synchronized() -> bool:
    return (await connect.output("timedatectl", "show", "-p", "NTPSynchronized", "--value")).strip() == "yes"


def _last_report() -> str:
    lines = (files.read(paths.LOG / "report.log") or "").splitlines()
    return lines[-1][:90] if lines else ""


async def status(kiosk: "Kiosk") -> str:
    """The line under the heading of the settings."""
    say, link, (nic, _) = kiosk.say, network.link(), await route()
    wifi = say.show("WIFI_NONE" if not any(connect.NET.glob("wl*")) else "WIFI_DISCONNECTED")
    if link.kind == "wifi":
        wifi = say.show("WIFI_CONNECTED", link.name)
    address = link.address or say.show("NO_NETWORK" if link.kind == "none" else "NO_ADDR")
    return say.show("STATUS_LINE", address, mac(nic), time.strftime("%H:%M"),
                    say.show("TIME_SYNC" if await _synchronized() else "TIME_NOSYNC"), wifi, _last_report()[:60] or say.show("NEVER"))


async def _host(kiosk: "Kiosk", title: str, server: str, port: int = 0, more: str = "") -> str:
    """A computer: its name looked up, its port tried."""
    host, own = connect.address(server)
    found = [host] if values.is_ip(host) else await connect.addresses(host)
    if not found:
        return f"{title} {host}: name {kiosk.say.show('DIAG_NOTFOUND')} (DNS)"
    port = port or own
    reached = await connect.port_state(found[0], port, 3) == "open"
    return f"{title} {host} ({found[0]}): port {port} {kiosk.say.show('DIAG_OK' if reached else 'DIAG_FAIL')}{more}"


async def _network(kiosk: "Kiosk") -> list[str]:
    nic, gateway = await route()
    state = (files.read(connect.NET / nic / "operstate") or "").strip() if nic else ""
    lines = [f"Network card    {nic or 'none'}  {state}  MAC {mac(nic)}", f"IP address      {network.link().address}"]
    if kiosk.settings.get("DOT1X") != "off":
        lines.append(f"802.1X          {(await connect.output(str(paths.HOME / 'dot1x.sh'), 'status')).strip()}")
    pinged = gateway and "bytes from" in await connect.output("ping", "-c1", "-W1", gateway)
    lines.append(f"Gateway         {gateway or 'none'}" + (f"  ({kiosk.say.show('DIAG_OK' if pinged else 'DIAG_FAIL')})" if gateway else ""))
    servers = [line.split()[1] for line in (files.read(RESOLVERS) or "").splitlines() if line.startswith("nameserver ")]
    synchronized = "yes" if await _synchronized() else "no"
    return [*lines, f"DNS servers     {' '.join(servers)}", f"Time            {time.strftime('%H:%M:%S')}, synchronized: {synchronized}"]


async def _remote(kiosk: "Kiosk") -> list[str]:
    settings = kiosk.settings
    lines = [] if settings.get("BROKER") else ["Remote desktop  no broker or PC set"]
    # through an RD Gateway the brokers are not reached straight: the gateway on its HTTPS port is what counts
    if gateway := settings.get("RDP_GATEWAY"):
        lines.append(await _host(kiosk, "RD Gateway     ", gateway, 443, f"   use: {settings.get('RDP_GATEWAY_USE')}"))
    others = settings.get("CONNECTIONS") if central.setup_kind(settings) == "workgroup" else ""
    for server in values.words(f"{settings.get('BROKER')} {settings.get('BROKER_FALLBACK')} {others}"):
        lines.append(await _host(kiosk, "Remote desktop ", server))
    version = await connect.output("xfreerdp3", "/version")
    lines.append(f"Transport       {settings.get('TRANSPORT')}, {version.splitlines()[0] if version else 'FreeRDP ?'}")
    if settings.get("VPN") != "off":        # the state of the tunnel as the last report saw it (vpn.sh runs as root)
        lines.append(f"VPN             {conf.parse(files.read(paths.RUN / 'openthinrdp-status.txt')).get('VPN', '')}")
    share, last = settings.get("MGMT_SHARE"), _last_report()
    return [*lines, f"Management      {share or 'none'}" + (f"   last report: {last}" if share and last else "")]


async def report(kiosk: "Kiosk") -> str:
    """What the support asks first on the phone. A few seconds at most."""
    version = (files.read(paths.HOME / "VERSION") or "").strip()
    events = (files.read(paths.EVENTS) or "").splitlines()[-10:]
    head = f"OpenThinRDP {version}   {socket.gethostname()}   {time.strftime('%Y-%m-%d %H:%M')}"
    return "\n".join([head, "", *await _network(kiosk), "", *await _remote(kiosk), "", "Last events:", *events])
