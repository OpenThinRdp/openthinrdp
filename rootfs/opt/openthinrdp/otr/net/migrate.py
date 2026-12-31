"""From ifupdown and dhcpcd to networkd and resolved on a device already installed, and back (run net.migrate).

At every start (openthinrdp-network.service). The new network has to reach what the old one reached at this same start,
within 60 s; if not the old one is back by itself, and no second try before another version or other network settings
(apply.py). A start cut off in the middle is undone at the next one (and by ExecStopPost: "recover"). Going back to a
version from before this one brings the old network back."""

import sys
from typing import Protocol

from .migrate_device import Migrating, Reach

FIRST = "0.5.0"  # the first version on networkd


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
    if machine.older(FIRST):  # gone back to it: this program is still here, the old network stays
        return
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


def _back(machine: Machine, reason: str) -> None:
    machine.to_old()
    machine.keep(f"failed {machine.version} {reason}")
    machine.event(
        f"network: the switch to networkd failed ({reason}): the old network is back, tried again with the next "
        "version or when its settings change"
    )


def main(arguments: list[str]) -> int:
    match arguments:
        case ["boot"]:
            boot(Migrating())
        case ["recover"]:
            recover(Migrating())
        case ["status"]:
            print(Migrating().record() or "old (ifupdown)")
        case _:
            print("usage: run net.migrate boot | recover | status", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
