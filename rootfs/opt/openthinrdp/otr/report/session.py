"""The status of the session: who is in it, on which machine, over what and how well."""

import re

from .. import device, paths, shell
from .about import Facts


def session(facts: Facts) -> str:
    if not facts.in_session:
        return "none"
    return f"active ({facts.session_user})" if facts.session_user else "active"


def session_server(facts: Facts) -> str | None:
    """The session host after the broker's redirect (address:port, written by the kiosk), by its name in the DNS. Read
    as data: an address only, a name only of the letters of a host name."""
    address = facts.kiosk(paths.SESSION_SERVER, 80).rpartition(":")[0].removeprefix("[").removesuffix("]")
    if not facts.in_session or not re.fullmatch(r"[0-9]{1,3}(\.[0-9]{1,3}){3}|[0-9a-fA-F:]{2,39}", address):
        return None
    words = shell.output("getent", "hosts", address, timeout=3).split()
    name = words[1] if len(words) > 1 else ""
    return name if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", name) else address


def quality(facts: Facts) -> str | None:
    """Latency and traffic of the session. The kiosk account writes the file: numbers only."""
    q = facts.kiosk(paths.SESSION_QUALITY, 256).split()[:6]
    if not facts.in_session or len(q) < 6 or not all(re.fullmatch(r"0|[1-9][0-9]{0,14}", x) for x in q) or q[0] == "0":
        return None
    samples, total, _, received, _, seconds = map(int, q)
    tenths = total // samples
    return f"{tenths // 10}.{tenths % 10} ms {received * 8 // 1000 // max(seconds, 1)} kbit/s"


def transport(facts: Facts) -> str:
    in_use = "no session"
    if facts.in_session:
        in_use = "udp" if "xfreerdp3" in shell.output("ss", "-uanp") else "tcp"
    udp = "" if "~udp" in device.freerdp() else ", FreeRDP without UDP"
    return f"{facts.settings.get('TRANSPORT')} (in use: {in_use}{udp})"
