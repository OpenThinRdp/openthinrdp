"""The status of the session: who is in it, on which machine, over what and how well."""

import os
import re

from .. import shell
from .about import Device


def session(d: Device) -> str:
    if not d.in_session:
        return "none"
    return f"active ({d.session_user})" if d.session_user else "active"


def session_server(d: Device) -> str | None:
    """The session host after the broker's redirect (address:port, written by the kiosk), by its name in the DNS. Read
    as data: an address only, a name only of the letters of a host name."""
    address = d.facts["vm"].rpartition(":")[0].removeprefix("[").removesuffix("]")
    if not d.in_session or not re.fullmatch(r"[0-9]{1,3}(\.[0-9]{1,3}){3}|[0-9a-fA-F:]{2,39}", address):
        return None
    words = shell.output("getent", "hosts", address, timeout=3).split()
    name = words[1] if len(words) > 1 else ""
    return name if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", name) else address


def quality(d: Device) -> str | None:
    """Latency and traffic of the session. The kiosk account writes the file: numbers only."""
    q = d.facts["quality"].split()[:7]
    if not d.in_session or len(q) < 7 or not all(re.fullmatch(r"0|[1-9][0-9]{0,14}", x) for x in q) or q[0] == "0":
        return None
    samples, total, _, received_before, received, _, seconds = map(int, q)
    tenths = total // samples
    return f"{tenths // 10}.{tenths % 10} ms {(received - received_before) * 8 // 1000 // max(seconds, 1)} kbit/s"


def transport(d: Device) -> str:
    in_use = "no session"
    if d.in_session:
        in_use = "udp" if "xfreerdp3" in shell.output("ss", "-uanp") else "tcp"
    # as a service there is no HOME, and without it xfreerdp3 prints nothing
    built = shell.output("xfreerdp3", "--buildconfig", env={"HOME": os.environ.get("HOME") or "/root"})
    udp = "" if "WITH_RDPEUDP=ON" in built else ", FreeRDP without UDP"
    return f"{d.settings.get('TRANSPORT')} (in use: {in_use}{udp})"
