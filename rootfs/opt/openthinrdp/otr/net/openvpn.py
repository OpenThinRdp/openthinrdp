"""OpenVPN: its own service, its profile and password from the manager, the DNS of the tunnel set at up and down."""

import ipaddress
import re
import shutil
import subprocess
import time
from pathlib import Path

from .. import events, files, paths
from . import Refused, run, secret_path, store_secret, switched
from .render import Get, domain
from .tunnel import ROOM, dns_off, dns_on, say

UP = ROOM / "openvpn.up"

REFUSED = ROOM / "openvpn.authfail"

SERVICE = "openthinrdp-vpn.service"


# --- OpenVPN ----------------------------------------------------------------------------------------------------------
def _active(unit: str) -> bool:
    return run("systemctl", "is-active", "-q", unit).returncode == 0


def ovpn_stop() -> None:
    active = _active(SERVICE)
    if active:
        run("systemctl", "stop", SERVICE)
    if active or UP.exists():
        dns_off()
    UP.unlink(missing_ok=True)
    if active:
        events.event("VPN: OpenVPN stopped")


def ovpn_start(get: Get) -> None:
    if not shutil.which("openvpn") and run(str(paths.HOME / "need.sh"), "openvpn").returncode:
        say("openvpn: openvpn could not be installed (no Internet?)")
        return
    if not files.read(secret_path("vpn-openvpn.conf")):
        say("openvpn: no profile (send it from the manager: VPN profile...)")
        return
    # routes and DNS are options of the openvpn command: changed, the tunnel is made again
    wanted, kept = f"{get('VPN_ROUTES')}|{get('VPN_DNS')}", ROOM / "openvpn.sig"
    active = _active(SERVICE)
    if active and files.read(kept) == wanted:
        return
    files.write(kept, wanted)
    if not (active or REFUSED.exists()):
        say("openvpn: connecting")
    run("systemctl", "restart" if active else "start", "--no-block", SERVICE)


def openvpn_command(get: Get, profile: Path, auth: Path) -> list[str]:
    command = ["openvpn", "--config", str(profile)]
    if files.read(auth):
        command += ["--auth-user-pass", str(auth)]
    for route in re.findall(r"[^ ,;]+", get("VPN_ROUTES")):
        network = ipaddress.ip_network(route, strict=False)
        command += ["--route", str(network.network_address), str(network.netmask)]
    script = f"{paths.HOME}/vpn.sh openvpn-"
    return command + [
        "--auth-nocache",
        "--auth-retry",
        "none",
        "--script-security",
        "2",
        "--up",
        script + "up",
        "--down",
        script + "down",
        "--down-pre",
        "--status",
        str(ROOM / "openvpn.status"),
        "30",
    ]


def ovpn_run(get: Get) -> int:
    profile = secret_path("vpn-openvpn.conf")
    if not files.read(profile):
        return 1
    # user or password refused: the next try in an hour, or as soon as the manager sends them again. Tried again every
    # 15 s (the service restarts) a wrong password would lock the account on a server that checks a domain
    if REFUSED.exists():
        when = time.strftime("%H:%M", time.localtime(time.time() + 3600))
        say(
            f"openvpn: user or password refused by the server, next try {when} (send them again from the "
            "manager: VPN profile...)"
        )
        time.sleep(3600)
        REFUSED.unlink(missing_ok=True)
    command = openvpn_command(get, profile, secret_path("vpn-openvpn.auth"))
    with subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace"
    ) as tunnel:
        assert tunnel.stdout
        for line in tunnel.stdout:
            print(line, end="", flush=True)
            if "AUTH_FAILED" in line:
                REFUSED.touch()
                events.event("VPN: OpenVPN user or password refused by the server: next try in an hour")
    return tunnel.returncode


def ovpn_updown(get: Get, up: bool, environment: dict[str, str]) -> None:
    """Called by openvpn, with what the server pushes in the environment."""
    if not up:
        dns_off()
        UP.unlink(missing_ok=True)
        say("openvpn: down, reconnecting")
        events.event("VPN: OpenVPN disconnected")
        return
    pushed = (environment.get(f"foreign_option_{n}", "").split() for n in range(1, 31))
    servers = get("VPN_DNS").split() or [w[2] for w in pushed if w[:2] == ["dhcp-option", "DNS"] and len(w) > 2]
    dns_on(environment.get("dev", "tun0"), servers, domain(get))
    files.write(UP, " ".join([environment.get("dev", "tun0"), *servers]))
    say("openvpn: up")
    events.event(f"VPN: OpenVPN connected ({environment.get('dev')}, {environment.get('ifconfig_local', '?')})")


def ovpn_check(get: Get) -> None:
    if not switched() and (kept := (files.read(UP) or "").split()):  # DHCP wrote resolv.conf again
        dns_on(kept[0], kept[1:], domain(get))


# --- what the manager sends -------------------------------------------------------------------------------------------
# every option of openvpn(8) that runs a program, loads code or writes a file; a line can name it with "--" and in
# quotes
RUNS = re.compile(
    r"""^[ \t]*["']?(--)?(script-security|up|down|up-restart|route-up|route-pre-down|ipchange|iproute|tls-verify|"""
    r"""tls-export-cert|auth-user-pass-verify|client-connect|client-disconnect|learn-address|plugin|"""
    r"""management[a-z-]*|daemon|inetd|log|log-append|writepid|cd|chroot|status|config|tmp-dir|engine|providers|"""
    r"""pkcs11-providers|"""
    r"""ifconfig-pool-persist)["']?([ \t]|$)""",
    re.MULTILINE | re.IGNORECASE,
)


def _restart_openvpn(get: Get) -> None:
    REFUSED.unlink(missing_ok=True)
    if get("VPN") == "openvpn":
        run("systemctl", "restart", "--no-block", SERVICE)


def profile(get: Get, sent: str) -> str:
    if not re.search(r"^[ \t]*(remote|client)([ \t]|$)", sent, re.MULTILINE):
        raise Refused("not an OpenVPN client profile (no remote or client line)")
    if RUNS.search(sent):
        raise Refused(
            "the profile runs commands or writes files (script-security, up/down, iproute, plugin...): "
            "remove those lines"
        )
    store_secret("vpn-openvpn.conf", sent)
    remote = re.search(r"^[ \t]*remote[ \t]+(\S+)[ \t]*(\S*)", sent, re.MULTILINE)
    events.event(f"VPN: OpenVPN profile received from the manager ({':'.join(remote.groups()) if remote else ''})")
    _restart_openvpn(get)
    if get("VPN") == "openvpn":  # the first profile: the service is not running yet
        ovpn_start(get)
    return "profile"


def auth(get: Get, sent: str) -> str:
    lines = sent.splitlines()[:2]
    if len(lines) < 2 or not lines[0]:
        raise Refused("two lines are needed: user and password")
    store_secret("vpn-openvpn.auth", "\n".join(lines) + "\n")
    events.event("VPN: OpenVPN user and password received from the manager")
    _restart_openvpn(get)
    return "auth"
