"""The device the switch to networkd runs on: what it reaches, and both ways of the switch."""

import contextlib
import json
import re
import shutil
import socket
import time
from dataclasses import dataclass
from pathlib import Path

from .. import apt, conf, device, events, files, paths, shell
from ..settings import values
from ..shell import run
from ..updates import packages, work
from . import RECORD, RESOLV, address, apply, ports, vpn, wired, wireless
from .render import WG

LIMIT = 60  # seconds for the new network to reach what the old one did
RESOLV_WAS = paths.STATE / "resolv.conf.before"
STUB = Path("/run/systemd/resolve/stub-resolv.conf")
RESOLVED = Path("/usr/lib/systemd/system/systemd-resolved.service")
OLD_UNITS = ("networking.service", "ifup@.service")
NEW_UNITS = ("systemd-networkd.service", "systemd-resolved.service")


@dataclass(frozen=True)
class Reach:
    address: bool = False
    gateway: bool = False
    servers: frozenset[str] = frozenset()

    def lacks(self, before: "Reach") -> str:
        """What BEFORE had and this has not, "" when nothing."""
        missing = [
            name
            for name, had, has in (
                ("no address", before.address, self.address),
                ("the gateway does not answer", before.gateway, self.gateway),
            )
            if had and not has
        ]
        return ", ".join(missing + [f"{server} not reached" for server in sorted(before.servers - self.servers)])


class Migrating:
    """The device this runs on, taken to the new network and back."""

    def __init__(self) -> None:
        self.version = device.version()

    def record(self) -> str:
        return files.old(RECORD).strip()

    def keep(self, record: str) -> None:
        RECORD.parent.mkdir(parents=True, exist_ok=True)
        files.write(RECORD, record + "\n")

    def event(self, text: str) -> None:
        events.event(text)

    def has_old(self) -> bool:
        """ifupdown is there and has adapters to bring up (an image may carry the program with nothing but lo)."""
        configured = files.old(Path("/etc/network/interfaces"))
        return (
            Path("/usr/sbin/ifup").exists()
            and re.search(r"^iface (?!lo )\S+ inet ", configured, re.MULTILINE) is not None
        )

    def older(self, version: str) -> bool:
        return not work.reaches(self.version, version)

    def reach(self, wanted: Reach | None) -> Reach:
        """Waited for: what WANTED had, or without it an address and its gateway."""
        servers = _servers(conf.Layers())
        end = time.monotonic() + LIMIT
        while True:
            found = _measure(servers if wanted is None else {k: v for k, v in servers.items() if k in wanted.servers})
            done = found.address and found.gateway if wanted is None else not found.lacks(wanted)
            if done or time.monotonic() >= end:
                return found
            time.sleep(1)

    def prepare(self) -> str:
        """resolved, installed here and not by the update: its setup takes resolv.conf over. Why it cannot be, "" when
        it is."""
        if not RESOLV_WAS.exists() and (now := files.old(RESOLV)):
            files.write(RESOLV_WAS, now)
        if RESOLVED.exists():
            return ""
        run("chattr", "-i", str(RESOLV))
        try:
            # from what the update brought for it (updates/packages.py): a device without Internet moves too
            apt.offline_first(packages.KEPT_FOR_THE_NETWORK, lambda: apt.add("systemd-resolved"))
        except apt.Refused as why:
            return f"systemd-resolved: {why}"
        shutil.rmtree(packages.KEPT_FOR_THE_NETWORK, ignore_errors=True)
        # the bus was started before the account of resolved was made: until it reads its rules again nothing reaches
        # resolved, and each resolvconf of the old network (at its stop) waits 25 s, then fails
        run("systemctl", "reload", "dbus")
        shell.checked(run("systemctl", "restart", "systemd-resolved"))
        return ""

    def to_new(self) -> str:
        run("chattr", "-i", str(RESOLV))
        if self.has_old():
            # one ifdown after the other: stopping the units first runs two at a time on the same adapter
            run("ifdown", "-a", "--force", "--exclude=lo")
            run("systemctl", "stop", "networking.service", "ifup@*.service")
            run("pkill", "-x", "dhcpcd")
        run("systemctl", "mask", *OLD_UNITS)
        run("systemctl", "unmask", *NEW_UNITS)
        if run("systemctl", "enable", "--now", *NEW_UNITS).returncode:
            return "networkd or resolved did not start"
        if not RESOLV.is_symlink():
            RESOLV.unlink(missing_ok=True)
            RESOLV.symlink_to(STUB)
        settings = conf.Layers()
        apply.apply(settings)
        apply.write(settings, apply.NETDIR)  # also where the record does not say "switched" yet (a new image)
        run("networkctl", "reload")
        vpn.apply(settings)
        return ""

    def to_old(self) -> None:
        run("systemctl", "disable", "--now", "systemd-networkd.socket", *NEW_UNITS)
        run("systemctl", "stop", "openthinrdp-wifi@*.service")
        apply.WIFI_ON.unlink(missing_ok=True)
        apply.put_aside()
        with contextlib.suppress(apt.Refused):
            apt.remove("systemd-resolved")
        if was := files.read(RESOLV_WAS):
            RESOLV.unlink(missing_ok=True)
            files.write(RESOLV, was)
            RESOLV_WAS.unlink()
        run("systemctl", "unmask", *OLD_UNITS)
        # ifupdown that came with the old version, onto an image made for networkd, is left disabled: no next start
        run("systemctl", "enable", "networking.service")
        run("ip", "link", "del", WG)
        for nic in wired() + wireless():  # ifup refuses an address that is already there
            run("ip", "addr", "flush", "dev", nic)
        shell.checked(run("systemctl", "restart", "networking.service"))
        run("ifup", "-a", "--allow=hotplug")
        shell.checked(run("systemctl", "start", "--no-block", "openthinrdp-boot.service"))


def _servers(settings: conf.Layers) -> dict[str, tuple[str, int]]:
    """The computers of the settings the device talks to: the folder and the broker."""
    share = values.share_server(settings.get("MGMT_SHARE"))
    broker = settings.get("BROKER")
    found = [(share, 445)] if share else []
    if broker:
        found.append(values.host_port(broker))
    return {f"{host}:{port}": (host, port) for host, port in found}


def _measure(servers: dict[str, tuple[str, int]]) -> Reach:
    nics = wired() + wireless()
    routes = json.loads(run("ip", "-j", "-4", "route", "show", "default").stdout or "[]")
    gateway = next((r for r in routes if r.get("dev") in nics), None)
    return Reach(
        any(address(n) for n in nics),
        gateway is not None and _answers(gateway.get("gateway", ""), gateway["dev"]),
        frozenset(name for name, (host, port) in servers.items() if ports.knock(host, port, 3) == "open"),
    )


def _answers(gateway: str, nic: str) -> bool:
    """To ARP: a ping may be filtered. A route without a gateway has nobody to ask."""
    if not gateway:
        return True
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.sendto(b"", (gateway, 9))
        except OSError:
            return False
    time.sleep(0.2)
    state = run("ip", "neigh", "show", gateway, "dev", nic).stdout.split()
    return bool(state) and state[-1] not in ("FAILED", "INCOMPLETE")
