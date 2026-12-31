"""What the device is connected to and how: the lines of the diagnostics page and the status line of the settings.

The labels of the diagnostics stay in English in every language: the support reads them over the phone and in the
bundle."""

import asyncio
import time
from typing import TYPE_CHECKING

from .. import conf, connect, device, events, files, hardware, net, paths, proxy, shell, texts
from ..net import ports
from ..settings import central, values
from . import network

if TYPE_CHECKING:
    from .state import Kiosk


def mac(found: hardware.Network, nic: str) -> str:
    return found.attribute(nic, "address") if nic else ""


async def _synchronized() -> bool:
    return (await shell.answer("timedatectl", "show", "-p", "NTPSynchronized", "--value")).strip() == "yes"


def _last_report() -> str:
    lines = files.lines(files.read(paths.LOG / "report.log"))
    return lines[-1] if lines else ""


async def dot1x() -> str:
    """802.1X as its program says it."""
    return (await shell.answer(str(paths.HOME / "run"), "net.dot1x", "status")).strip()


async def status(kiosk: "Kiosk") -> str:
    """The line under the heading of the settings."""
    say, link, found = kiosk.say, await asyncio.to_thread(network.link), hardware.network()
    wifi = say.show("WIFI_DISCONNECTED" if found.wifi else "WIFI_NONE")
    if link.kind == "wifi":
        wifi = say.show("WIFI_CONNECTED", link.name)
    address = link.address or say.show("NO_NETWORK" if link.kind == "none" else "NO_ADDR")
    return say.show(
        "STATUS_LINE",
        address,
        mac(found, found.main),
        texts.hour(kiosk.settings),
        say.show("TIME_SYNC" if await _synchronized() else "TIME_NOSYNC"),
        wifi,
        _last_report()[:60] or say.show("NEVER"),
    )


async def _host(kiosk: "Kiosk", title: str, server: str, default: int = values.RDP_PORT) -> str:
    """A computer: its name looked up, its port tried."""
    host, port = values.host_port(server, default)
    found = [host] if values.is_ip(host) else await connect.addresses(host)
    if not found:
        return f"{title} {host}: name {kiosk.say.show('DIAG_NOTFOUND')} (DNS)"
    reached = await ports.state(found[0], port, 3) == "open"
    return f"{title} {host} ({found[0]}): port {port} {kiosk.say.show('DIAG_OK' if reached else 'DIAG_FAIL')}"


async def _gateway(kiosk: "Kiosk", gateway: str) -> str:
    """The RD Gateway: tried on the HTTPS port, unless its name says another."""
    said = await _host(kiosk, "RD Gateway     ", gateway, 443)
    return f"{said}   use: {kiosk.settings.get('RDP_GATEWAY_USE')}"


async def _network(kiosk: "Kiosk") -> list[str]:
    found, gateway = hardware.network(), hardware.route()[0]
    nic = found.main
    state = found.attribute(nic, "operstate") if nic else ""
    link = await asyncio.to_thread(network.link)
    lines = [f"Network card    {nic or 'none'}  {state}  MAC {mac(found, nic)}", f"IP address      {link.address}"]
    if kiosk.settings.get("DOT1X") != "off":
        lines.append(f"802.1X          {await dot1x()}")
    pinged = gateway and "bytes from" in await shell.answer("ping", "-c1", "-W1", gateway)
    lines.append(
        f"Gateway         {gateway or 'none'}"
        + (f"  ({kiosk.say.show('DIAG_OK' if pinged else 'DIAG_FAIL')})" if gateway else "")
    )
    synchronized = "yes" if await _synchronized() else "no"
    return [
        *lines,
        f"DNS servers     {' '.join(net.nameservers())}",
        f"Time            {texts.hour(kiosk.settings, seconds=True)}, synchronized: {synchronized}",
    ]


async def _proxy(kiosk: "Kiosk") -> list[str]:
    """PROXY, tried with a site of the project on the Internet."""
    settings = kiosk.settings
    if not (site := proxy.read(settings.get("PROXY"))):
        return []
    how = await asyncio.to_thread(proxy.reach, settings, "github.com", 443, 4, quiet=True)
    said = proxy.SAID.get(how) or kiosk.say.show("DIAG_OK" if how == proxy.YES else "DIAG_FAIL")
    return [f"Proxy           {site.address}: {said}"]


async def _remote(kiosk: "Kiosk") -> list[str]:
    settings = kiosk.settings
    lines = [] if settings.get("BROKER") else ["Remote desktop  no broker or PC set"]
    # through an RD Gateway the brokers are not reached straight: the gateway on its HTTPS port is what counts
    tried = [_gateway(kiosk, gateway)] if (gateway := settings.get("RDP_GATEWAY")) else []
    others = settings.get("CONNECTIONS") if central.setup_kind(settings) == "workgroup" else ""
    for server in values.words(f"{settings.get('BROKER')} {settings.get('BROKER_FALLBACK')} {others}"):
        tried.append(_host(kiosk, "Remote desktop ", server))
    lines += await asyncio.gather(*tried)  # all at once: a name or a port that does not answer takes seconds
    version = await asyncio.to_thread(device.freerdp)
    lines.append(f"Transport       {settings.get('TRANSPORT')}, FreeRDP {version or '?'}")
    if settings.get("VPN") != "off":  # the state of the tunnel as the last report saw it (vpn.sh runs as root)
        lines.append(f"VPN             {conf.parse(files.read(paths.STATUS)).get('VPN', '')}")
    share, last = settings.get("MGMT_SHARE"), _last_report()[:90]
    return [*lines, f"Management      {share or 'none'}" + (f"   last report: {last}" if share and last else "")]


async def report(kiosk: "Kiosk") -> str:
    """What the support asks first on the phone. A few seconds at most."""
    version = device.version()
    last = events.read()[-10:]
    head = f"OpenThinRDP {version}   {kiosk.device}   {time.strftime(events.MINUTE)}"
    network_lines = [*await _network(kiosk), *await _proxy(kiosk)]
    return "\n".join([head, "", *network_lines, "", *await _remote(kiosk), "", "Last events:", *last])
