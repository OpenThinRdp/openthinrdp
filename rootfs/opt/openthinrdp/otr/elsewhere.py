"""The sessions open on the other thin clients of the management folder: the report writes the list, the kiosk asks it
at a sign-in (a session taken from another device closes there)."""

import re
import time

from . import files, paths

LISTED = paths.STATE / "sessions-elsewhere"  # user|hostname|IP
OLD = 900  # seconds without a new list: the management folder is out of reach, and the list says nothing


def _short(user: str) -> str:
    """The name alone of DOMAIN\\user or user@domain, in small letters: the same person however typed."""
    return user.lower().rpartition("\\")[2].partition("@")[0]


def keep(reports: list[dict[str, str]]) -> None:
    """The sessions in REPORTS, those of the other devices made in the last minutes."""
    lines = ""
    for r in reports:
        if (session := re.fullmatch(r"active \((.*)\)", r.get("SESSION", ""))) and (user := _short(session[1])):
            lines += f"{user}|{r.get('HOSTNAME', '')}|{r.get('IP', '').partition('/')[0]}\n"
    files.write(LISTED, lines)


def of(user: str) -> str:
    """ "name (address)" of another thin client where the user has a session now; "" = none."""
    try:
        if time.time() - LISTED.stat().st_mtime > OLD:
            return ""
    except OSError:
        return ""
    short = _short(user)
    for line in (files.read(LISTED) or "").splitlines():
        who, host, ip = [*line.split("|"), "", ""][:3]
        if who == short:
            return f"{host} ({ip})" if ip else host
    return ""
