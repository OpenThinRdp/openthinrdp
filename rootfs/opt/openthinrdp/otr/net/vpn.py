"""The VPN of the device (VPN=wireguard|openvpn|tailscale|off), for devices outside the office: the broker, the folder
and the DNS of the office through the tunnel. vpn.sh, root.
    vpn apply         the tunnel as the settings say (apply.sh)
    vpn check         every 5 minutes (report.sh): the WireGuard server looked up again when the tunnel is silent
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
import shutil
import sys

from .. import conf, events, files
from . import receive, secret_path, tailscale
from .openvpn import UP, auth, ovpn_check, ovpn_run, ovpn_start, ovpn_stop, ovpn_updown, profile
from .render import Get
from .tunnel import ROOM, STATE, lock
from .wg import psk, public, wg_check, wg_down, wg_status, wg_up


def apply(settings: conf.Layers) -> int:
    with lock(float(os.environ.get("OTR_LOCK_WAIT", "300"))) as mine:
        if not mine:
            events.event("VPN: the lock of the tunnel was not released in time, gave up")
            return 1
        kind, get = settings.get("VPN"), settings.get
        if kind != "tailscale":
            tailscale.down()
        if kind != "openvpn":
            ovpn_stop()
        if kind != "wireguard":
            wg_down()
        match kind:
            case "wireguard":
                wg_up(get)
            case "openvpn":
                ovpn_start(get)
            case "tailscale":
                tailscale.up()
            case _:
                STATE.unlink(missing_ok=True)
    return 0


def check(get: Get) -> None:
    with lock(0) as mine:
        if mine:
            match get("VPN"):
                case "wireguard":
                    wg_check(get)
                case "openvpn":
                    ovpn_check(get)
                case "tailscale":
                    tailscale.check()


def status(get: Get) -> str:
    match get("VPN"):
        case "wireguard":
            return wg_status(get)
        case "openvpn":
            return "openvpn: up" if UP.exists() else (files.read(STATE) or "openvpn: down").strip()
        case "tailscale":
            return tailscale.status()
    return "off"


SENT = {"profile": (profile, 262144), "auth": (auth, 4096), "psk": (psk, 200)}


def main(arguments: list[str]) -> int:
    if os.getuid() == 0:
        ROOM.mkdir(mode=0o700, parents=True, exist_ok=True)
    settings = conf.Layers()
    get = settings.get
    match arguments:
        case ["apply"]:
            return apply(settings)
        case ["check"]:
            check(get)
        case ["status"]:
            print(status(get))
        case ["pubkey"]:
            if (private := (files.read(secret_path("vpn-wg.key")) or "").strip()) and shutil.which("wg"):
                print(public(private))
        case ["profile" | "auth" | "psk" as what]:
            take, limit = SENT[what]
            return receive(lambda sent: take(get, sent), limit)
        case ["openvpn-run"]:
            return ovpn_run(get)
        case ["openvpn-up" | "openvpn-down" as what, *_]:
            ovpn_updown(get, what == "openvpn-up", dict(os.environ))
        case _:
            print("usage: vpn.sh apply | check | status | pubkey | profile | auth | psk")
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
