"""The VPN of the device (VPN=wireguard|openvpn|tailscale|off), for devices outside the office: the broker, the folder
and the DNS of the office through the tunnel. run net.vpn (the manager: vpn.sh), root.
    vpn apply         the tunnel as the settings say (run apply)
    vpn check         every 5 minutes (the report): the WireGuard server looked up again when the tunnel is silent
    vpn status | pubkey
    vpn profile       the OpenVPN profile on stdin (the manager, over SSH: it holds secrets and never goes through the
                      folder)
    vpn auth          its user and password, two lines on stdin (the manager, over SSH)
    vpn psk           the WireGuard pre-shared key on stdin, empty = none (the manager, over SSH)
    vpn openvpn-run | openvpn-up | openvpn-down
                      openthinrdp-vpn.service and the scripts openvpn calls
WireGuard is a .netdev and a .network of networkd: the private key is made on the device and never leaves it (a secret),
its public key goes to the report. OpenVPN and Tailscale are their own services; the DNS of the tunnel is resolved's
(resolvectl)."""

import os
import sys
from typing import Protocol

from .. import conf, events, steps
from . import openvpn, receive, tailscale, wg
from .tunnel import LOCK_WAIT, ROOM, STATE, dns_off, lock


class Kind(Protocol):
    """A module per kind of VPN."""

    def start(self, settings: conf.Layers, /) -> None: ...
    def stop(self) -> None: ...
    def check(self, settings: conf.Layers, /) -> None: ...
    def status(self, settings: conf.Layers, /) -> str: ...


KINDS: dict[str, Kind] = {"tailscale": tailscale, "openvpn": openvpn, "wireguard": wg}


def apply(settings: conf.Layers) -> int:
    """The tunnel of the settings started once those of the other kinds are down."""
    with lock(LOCK_WAIT) as mine:
        if not mine:
            events.event("VPN: the lock of the tunnel was not released in time, gave up")
            return 1
        wanted = settings.get("VPN")
        for name, kind in KINDS.items():
            if name != wanted:
                steps.each(f"VPN {name}", (kind.stop,))  # one that cannot stop does not keep the wanted one down
        if wanted in KINDS:
            KINDS[wanted].start(settings)
        else:
            dns_off()  # a switch off with the tunnel up leaves its servers in resolv.conf, and nothing else to stop
            STATE.unlink(missing_ok=True)
    return 0


def check(settings: conf.Layers) -> None:
    with lock(0) as mine:
        if mine and (kind := KINDS.get(settings.get("VPN"))):
            kind.check(settings)


def status(settings: conf.Layers) -> str:
    kind = KINDS.get(settings.get("VPN"))
    return kind.status(settings) if kind else "off"


SENT = {"profile": (openvpn.profile, 262144), "auth": (openvpn.account, 4096), "psk": (wg.psk, 200)}


def main(arguments: list[str]) -> int:
    if os.getuid() == 0:
        ROOM.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (settings := conf.for_a_program()) is None:
        if arguments[:1] == ["openvpn-down"]:  # its DNS goes back with no setting
            openvpn.turned(conf.Layers(()), False, {})
        return 1
    match arguments:
        case ["apply"]:
            return apply(settings)
        case ["check"]:
            check(settings)
        case ["status"]:
            print(status(settings))
        case ["pubkey"]:
            if key := wg.public():
                print(key)
        case ["profile" | "auth" | "psk" as what]:
            take, limit = SENT[what]
            return receive(lambda sent: take(settings, sent), limit)
        case ["openvpn-run"]:
            return openvpn.serve(settings)
        case ["openvpn-up" | "openvpn-down" as what, *_]:
            openvpn.turned(settings, what == "openvpn-up", dict(os.environ))
        case _:
            print("usage: vpn.sh apply | check | status | pubkey | profile | auth | psk", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
