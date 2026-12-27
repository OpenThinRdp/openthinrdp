"""The status of the session: who is in it, on which machine, over what and how well."""

import re

from .. import paths, shell
from .about import Facts


def session(facts: Facts) -> str:
    if not facts.in_session:
        return "none"
    return f"active ({facts.session_user})" if facts.session_user else "active"


def session_server(facts: Facts) -> str | None:
    """The session host after the broker's redirect (address:port, written by the kiosk), by its name in the DNS;
    through a gateway the kiosk has its name alone. Read as data: an address, or the letters of a host name."""
    host = facts.kiosk(paths.SESSION_SERVER, 260).rpartition(":")[0].removeprefix("[").removesuffix("]")
    named = r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}"
    if not facts.in_session:
        return None
    if not re.fullmatch(r"[0-9]{1,3}(\.[0-9]{1,3}){3}|[0-9a-fA-F:]{2,39}", host):
        return host if re.fullmatch(named, host) else None
    words = shell.output("getent", "hosts", host, timeout=3).split()
    name = words[1] if len(words) > 1 else ""
    return name if re.fullmatch(named, name) else host


def quality(facts: Facts) -> str | None:
    """Latency and traffic of the session. The kiosk account writes the file: numbers only."""
    q = facts.kiosk(paths.SESSION_QUALITY, 256).split()[:6]
    if not facts.in_session or len(q) < 6 or not all(re.fullmatch(r"0|[1-9][0-9]{0,14}", x) for x in q) or q[0] == "0":
        return None
    samples, total, _, received, _, seconds = map(int, q)
    tenths = total // samples
    return f"{tenths // 10}.{tenths % 10} ms {received * 8 // 1000 // max(seconds, 1)} kbit/s"


def transport(facts: Facts) -> str:
    """The one in use: the last number of the quality line, which the kiosk writes from what FreeRDP says."""
    in_use = "no session"
    if facts.in_session:
        in_use = "udp" if facts.kiosk(paths.SESSION_QUALITY, 256).split()[6:7] == ["1"] else "tcp"
    return f"{facts.settings.get('TRANSPORT')} (in use: {in_use})"
