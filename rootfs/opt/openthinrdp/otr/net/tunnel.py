"""What the kinds of VPN share: one run at a time, the state said, the DNS of the tunnel."""

import contextlib
from collections.abc import Iterator
from pathlib import Path

from .. import files, paths, shell
from ..shell import run
from . import RESOLV, switched

ROOM = Path("/run/openthinrdp/vpn")
STATE = ROOM / "state"
LOCK_WAIT = 300  # seconds for the tunnel of another run


def say(text: str) -> None:
    files.write(STATE, text + "\n")


@contextlib.contextmanager
def lock(wait: float) -> Iterator[bool]:
    """One run at a time on the tunnel: nothing piles up behind it."""
    ROOM.mkdir(mode=0o700, parents=True, exist_ok=True)
    with files.locked(ROOM / "lock", wait) as mine:
        yield mine


# --- the DNS of the tunnel ------------------------------------------------------------------------------------------
# Until a device is switched to resolved (migrate.py) the tunnel's servers go in front of resolv.conf instead
RESOLV_BEFORE = paths.STATE / "resolv.before"  # on the disk, as the resolv.conf it is put back into
OURS = "# OpenThinRDP VPN"


def _write_resolv(text: str) -> None:
    fixed = "i" in run("lsattr", "-d", str(RESOLV)).stdout[:20]  # immutable with DNS servers in the settings
    if fixed:
        run("chattr", "-i", str(RESOLV))
    try:
        files.write_mountable(RESOLV, text)
    finally:
        if fixed:
            run("chattr", "+i", str(RESOLV))


def dns_on(device: str, servers: list[str], search: str) -> None:
    if not servers:
        return
    if switched():
        shell.checked(run("resolvectl", "dns", device, *servers))
        shell.checked(run("resolvectl", "domain", device, *filter(None, (search,))))
        return
    now = files.old(RESOLV)  # not read is not empty: the DNS to put back would be lost
    if not now.startswith(OURS):
        RESOLV_BEFORE.parent.mkdir(parents=True, exist_ok=True)
        files.write(RESOLV_BEFORE, now)
    words = [line.split() for line in files.old(RESOLV_BEFORE).split("\n")]
    names = dict.fromkeys([*servers, *(w[1] for w in words if w[:1] == ["nameserver"])])
    domains = dict.fromkeys(filter(None, [search, *(d for w in words if w[:1] == ["search"] for d in w[1:])]))
    text = "\n".join(
        [OURS, *([f"search {' '.join(domains)}"] if domains else []), *(f"nameserver {n}" for n in list(names)[:3]), ""]
    )
    if text != now:
        _write_resolv(text)


def dns_off() -> None:
    """With resolved the servers of a tunnel go with its interface."""
    if files.old(RESOLV).startswith(OURS) and RESOLV_BEFORE.exists():
        _write_resolv(files.old(RESOLV_BEFORE))
    RESOLV_BEFORE.unlink(missing_ok=True)
