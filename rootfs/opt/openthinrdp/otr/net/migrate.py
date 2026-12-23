"""From ifupdown and dhcpcd to networkd and resolved on a device already installed, and back (network.sh).

At every start (openthinrdp-network.service). The new network has to reach what the old one reached at this same start,
within 60 s; if not the old one is back by itself, and no second try before another version or other network settings
(apply.py). A start cut off in the middle is undone at the next one (and by ExecStopPost: "recover"). Going back to a
version from before this one brings the old network back."""

import json
import re
import socket
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .. import conf, events, files, paths, shell
from . import RECORD, RESOLV, address, apply, run, vpn, why, wired, wireless

LIMIT = 60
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


class Machine(Protocol):
    version: str

    def record(self) -> str: ...
    def keep(self, record: str) -> None: ...
    def event(self, text: str) -> None: ...
    def has_old(self) -> bool: ...
    def older(self, version: str) -> bool: ...
    def reach(self, wanted: Reach | None) -> Reach: ...
    def prepare(self) -> str: ...
    def to_new(self) -> str: ...
    def to_old(self) -> None: ...


def boot(machine: Machine) -> None:
    state, _, rest = machine.record().partition(" ")
    if state == "new":
        if machine.older(rest) and machine.has_old():
            machine.to_old()
            machine.keep("")
            machine.event(f"network: back on ifupdown, this version ({machine.version}) is from before networkd")
    elif state == "trying":
        recover(machine)
    elif state == "failed" and rest.split(" ")[0] == machine.version:
        return
    elif not machine.has_old():  # an image made for networkd: nothing to keep
        machine.to_new()
        machine.keep(f"new {machine.version}")
    else:
        switch(machine)


def switch(machine: Machine) -> None:
    before = machine.reach(None)
    if not before.address:
        machine.event("network: no network at this start, the switch to networkd waits for the next one")
        return
    if problem := machine.prepare():  # nothing was touched: again at every start
        machine.event(f"network: still on ifupdown, where its settings cannot be changed: {problem}")
        return
    machine.keep(f"trying {machine.version}")
    if problem := machine.to_new() or machine.reach(before).lacks(before):
        _back(machine, problem)
    else:
        machine.keep(f"new {machine.version}")
        machine.event("network: now on systemd-networkd and resolved")


def recover(machine: Machine) -> None:
    if machine.record().startswith("trying"):
        _back(machine, "it was cut off before it was checked")


def _back(machine: Machine, why_: str) -> None:
    machine.to_old()
    machine.keep(f"failed {machine.version} {why_}")
    machine.event(
        f"network: the switch to networkd failed ({why_}): the old network is back, tried again with the next "
        "version or when its settings change"
    )


class This:
    """The device this runs on."""

    def __init__(self) -> None:
        self.version = (files.read(paths.HOME / "VERSION") or "").strip()

    def record(self) -> str:
        return (files.read(RECORD) or "").strip()

    def keep(self, record: str) -> None:
        RECORD.parent.mkdir(parents=True, exist_ok=True)
        files.write(RECORD, record + "\n")

    def event(self, text: str) -> None:
        events.event(text)

    def has_old(self) -> bool:
        """ifupdown is there and has adapters to bring up (an image may carry the program with nothing but lo)."""
        configured = files.read(Path("/etc/network/interfaces")) or ""
        return (
            Path("/usr/sbin/ifup").exists()
            and re.search(r"^iface (?!lo )\S+ inet ", configured, re.MULTILINE) is not None
        )

    def older(self, version: str) -> bool:
        return run("dpkg", "--compare-versions", self.version, "lt", version).returncode == 0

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
        if not RESOLV_WAS.exists() and (now := files.read(RESOLV)):
            files.write(RESOLV_WAS, now)
        if RESOLVED.exists():
            return ""
        said = shell.call(
            "common apt",
            'apt_update; w=$(apt_fits systemd-resolved)\n[ -n "$w" ] || { chattr -i /etc/resolv.conf\n'
            'apt_install systemd-resolved >&2; } || w="apt could not install it"\n'
            # the bus was started before the account of resolved was made: until it reads its rules again nothing
            # reaches resolved, and each resolvconf of the old network (at its stop) waits 25 s, then fails
            '[ -n "$w" ] || { systemctl reload dbus; systemctl restart systemd-resolved; } >&2; printf %s "$w"',
        )
        return f"systemd-resolved: {said.stdout.decode(errors='replace')}" if said.stdout else ""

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
        run("networkctl", "reload")
        vpn.apply(settings)
        return ""

    def to_old(self) -> None:
        run("systemctl", "disable", "--now", "systemd-networkd.socket", *NEW_UNITS)
        run("systemctl", "stop", "openthinrdp-wifi@*.service")
        apply.WIFI_ON.unlink(missing_ok=True)
        shell.call("common apt", "apt_purge_only '' systemd-resolved")
        if was := files.read(RESOLV_WAS):
            RESOLV.unlink(missing_ok=True)
            files.write(RESOLV, was)
            RESOLV_WAS.unlink()
        run("systemctl", "unmask", *OLD_UNITS)
        run("ip", "link", "del", "otr-wg")
        for nic in wired() + wireless():  # ifup refuses an address that is already there
            run("ip", "addr", "flush", "dev", nic)
        run("systemctl", "restart", "networking.service")
        run("ifup", "-a", "--allow=hotplug")
        run("systemctl", "start", "--no-block", "openthinrdp-boot.service")


def _servers(settings: conf.Layers) -> dict[str, tuple[str, int]]:
    """The computers of the settings the device talks to: the folder and the broker."""
    share = settings.get("MGMT_SHARE").replace("\\", "/").strip("/").split("/")[0]
    broker = settings.get("BROKER")
    found = [(share, 445)] if share else []
    if broker:
        host, _, port = shell.call("common", 'host_port "$1"', broker).stdout.decode().strip().rpartition(" ")
        found.append((host, int(port)))
    return {f"{host}:{port}": (host, port) for host, port in found}


def _measure(servers: dict[str, tuple[str, int]]) -> Reach:
    nics = wired() + wireless()
    routes = json.loads(run("ip", "-j", "-4", "route", "show", "default").stdout or "[]")
    gateway = next((r for r in routes if r.get("dev") in nics), None)
    return Reach(
        any(address(n) for n in nics),
        gateway is not None and _answers(gateway.get("gateway", ""), gateway["dev"]),
        frozenset(name for name, (host, port) in servers.items() if why.knock(host, port, 3) == "open"),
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


def main(arguments: list[str]) -> None:
    match arguments:
        case ["boot"]:
            boot(This())
        case ["recover"]:
            recover(This())
        case ["status"]:
            print(This().record() or "old (ifupdown)")


if __name__ == "__main__":
    main(sys.argv[1:])
