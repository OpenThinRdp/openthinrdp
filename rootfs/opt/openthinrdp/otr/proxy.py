"""The proxy of the site (PROXY, PROXY_EXCEPT), the one place that says which way a program goes to the Internet: the
downloads of the device (urlopen), apt, the browsers, Tailscale and, with RDP_PROXY, the remote desktop.
    run proxy URL       what apt asks for every address: the proxy, DIRECT, or nothing when PROXY is empty

An HTTP proxy, https addresses through CONNECT, a user name and a password by the "Basic" way. The network of the site
never goes through it: this device, names without a dot or ending in .local, private and link-local addresses, and what
PROXY_EXCEPT names."""

import base64
import http.client
import ipaddress
import re
import socket
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlsplit

from . import conf, events, files, paths
from .net import ports
from .settings import values

VALUE = re.compile(r"(?:http://)?(?:(?P<login>[^/]*)@)?(?P<host>\[[0-9A-Fa-f:.]+\]|[^:/@\[\]]+):(?P<port>[0-9]+)/?")
HIDDEN = "****"  # in place of a password that is shown
SECONDS = 10  # to reach the proxy, or what is behind it
# the network of the site, as far as a list of exceptions can say it
LOCAL = ("localhost", ".local", "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16")
# how a way to the Internet went
YES, NO, DOWN, AUTH, REFUSED = "yes", "no", "proxy-down", "proxy-auth", "proxy-refused"
SAID = {
    DOWN: "does not answer",
    AUTH: "asks for a user name and a password, or refuses those of PROXY",
    REFUSED: "refuses the connection (403)",
}


def _mark() -> Path:
    return paths.STATE / "proxy-said"


@dataclass(frozen=True)
class Proxy:
    host: str
    port: int
    user: str = ""
    password: str = ""

    @property
    def address(self) -> str:
        """Without the user and the password: what may be said."""
        return f"{self.host}:{self.port}"

    @property
    def url(self) -> str:
        """For the programs that take it as an address: the user and the password percent-encoded."""
        login = f"{quote(self.user, safe='')}:{quote(self.password, safe='')}@" if self.user else ""
        return f"http://{login}{self.address}"

    @property
    def freerdp(self) -> str:
        """For /proxy of FreeRDP: it takes the user and the password as they are, without percent-decoding."""
        login = f"{self.user}:{self.password}@" if self.user else ""
        return f"http://{login}{self.address}"


def read(value: str) -> Proxy | None:
    """The proxy of "[http://][user[:password]@]host:port"; None when VALUE is empty or none."""
    found = VALUE.fullmatch(value.strip())
    if not found or not values.is_port(found["port"]):
        return None
    user, _, password = (found["login"] or "").partition(":")
    return Proxy(found["host"], int(found["port"]), unquote(user), unquote(password))


def hidden(value: str) -> str:
    """VALUE as it may be shown, logged or written where others read: without its password."""
    proxy, found = read(value), VALUE.fullmatch(value.strip())
    if not proxy or not found or not proxy.password:
        return value
    return f"http://{quote(proxy.user, safe='')}:{HIDDEN}@{proxy.address}"


def direct(host: str, settings: conf.Layers) -> bool:
    """HOST is of the network of the site, or PROXY_EXCEPT names it: reached without the proxy."""
    host = host.strip("[]").rstrip(".").lower()
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None:
        local = address.is_private or address.is_loopback or address.is_link_local
    else:
        local = "." not in host or host.endswith((".local", ".localhost"))
    return local or any(_named(host, address, entry) for entry in exceptions(settings))


def exceptions(settings: conf.Layers) -> list[str]:
    return values.words(settings.get("PROXY_EXCEPT").lower())


def _named(host: str, address: Any, entry: str) -> bool:
    """ENTRY of PROXY_EXCEPT: *, a name (its subdomains too), .suffix, *.suffix, an address or a network."""
    if entry == "*":
        return True
    if address is not None:
        try:
            return address in ipaddress.ip_network(entry.strip("[]"), strict=False)
        except ValueError:
            return False
    name = entry.removeprefix("*").strip(".")
    return host == name or host.endswith(f".{name}")


def bypass(settings: conf.Layers) -> list[str]:
    """What goes straight, for the programs that keep their own list (browsers, Tailscale)."""
    listed = []
    for entry in exceptions(settings):
        if entry == "*" or "/" in entry or re.fullmatch(r"[0-9.]+|.*:.*", entry):
            listed.append(entry)
        else:
            name = entry.removeprefix("*").strip(".")
            listed += [name, f".{name}"]
    return [*LOCAL, *listed]


def of(settings: conf.Layers, host: str) -> Proxy | None:
    """The proxy to reach HOST through; None = straight."""
    proxy = read(settings.get("PROXY"))
    return proxy if proxy and not direct(host, settings) else None


def rdp(settings: conf.Layers, server: str) -> Proxy | None:
    """The proxy of the remote desktop connection to SERVER ("name[:port]"): only with RDP_PROXY=on."""
    if settings.get("RDP_PROXY") != "on":
        return None
    return of(settings, values.split_port(server)[0])


class _Handler(urllib.request.ProxyHandler):
    """The proxy for every request that is not for the network of the site, a redirected one too."""

    def __init__(self, settings: conf.Layers, proxy: Proxy) -> None:
        self.settings = settings
        super().__init__({"http": proxy.url, "https": proxy.url})

    def proxy_open(self, req: urllib.request.Request, proxy: str, type: str) -> Any:
        if direct(urlsplit(req.full_url).hostname or "", self.settings):
            return None
        return super().proxy_open(req, proxy, type)


def urlopen(request: str | urllib.request.Request, *, timeout: float) -> Any:
    """urllib.request.urlopen, through the proxy of the site when it has one. The errors are those of urlopen; what
    the proxy did wrong goes to the events, once."""
    settings = conf.Layers()
    url = request if isinstance(request, str) else request.full_url
    site = read(settings.get("PROXY"))
    if not site:
        return urllib.request.urlopen(request, timeout=timeout)  # nosemgrep
    proxy = of(settings, urlsplit(url).hostname or "")
    opener = urllib.request.build_opener(_Handler(settings, site))
    try:
        answer = opener.open(request, timeout=timeout)  # nosemgrep
    except urllib.error.HTTPError as e:
        if proxy and e.code == http.client.PROXY_AUTHENTICATION_REQUIRED:
            say(proxy, AUTH)
        raise
    except (OSError, http.client.HTTPException) as e:
        if proxy:
            say(proxy, failure(proxy, getattr(e, "reason", e)))
        raise
    if proxy:
        say(proxy, YES)
    return answer


def say(proxy: Proxy, how: str) -> None:
    """In the events, once until it changes: only what is of the proxy itself, never what was asked through it."""
    what = SAID.get(how, "")
    if what:
        events.once(_mark(), f"proxy {proxy.address} {what}")
    elif how == YES:
        events.once(_mark(), "")


def failure(proxy: Proxy, why: object) -> str:
    """What the error of a connection through PROXY says of it: the answer to CONNECT, or the proxy itself silent."""
    tunnel = re.search(r"Tunnel connection failed: (\d{3})", str(why))
    if tunnel:
        return {"407": AUTH, "403": REFUSED}.get(tunnel[1], NO)
    try:
        socket.create_connection((proxy.host.strip("[]"), proxy.port), SECONDS).close()
    except (OSError, UnicodeError):
        return DOWN
    return NO


def reach(settings: conf.Layers, host: str, port: int = 443, seconds: float = SECONDS, *, quiet: bool = False) -> str:
    """Whether HOST takes connections, the way the programs of the device go: YES, NO, or what the proxy did. Nothing
    is sent to it. QUIET: for who may not write the events (the screen)."""
    proxy = of(settings, host)
    try:
        if proxy is None:
            return YES if ports.knock(host, port, seconds) == "open" else NO
        tunnel = http.client.HTTPConnection(proxy.host.strip("[]"), proxy.port, timeout=seconds)
        login = base64.b64encode(files.to_bytes(f"{proxy.user}:{proxy.password}")).decode("ascii")
        tunnel.set_tunnel(host, port, {"Proxy-Authorization": f"Basic {login}"} if proxy.user else {})
        try:
            tunnel.connect()
        finally:
            tunnel.close()
    except (OSError, UnicodeError, http.client.HTTPException) as e:
        how = failure(proxy, e) if proxy else NO
        if proxy and not quiet:
            say(proxy, how)
        return how
    if proxy and not quiet:
        say(proxy, YES)
    return YES


def answer_apt(settings: conf.Layers, url: str) -> str:
    """For Acquire::...::Proxy-Auto-Detect of apt. "" leaves apt as it was."""
    proxy = read(settings.get("PROXY"))
    if not proxy:
        return ""
    return "DIRECT" if direct(urlsplit(url).hostname or "", settings) else proxy.url


def main(arguments: list[str]) -> int:
    try:
        settings = conf.Layers()
    except OSError:
        return 1
    if said := answer_apt(settings, arguments[0] if arguments else ""):
        print(said)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
