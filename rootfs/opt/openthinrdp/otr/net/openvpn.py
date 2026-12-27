"""OpenVPN: its own service, its profile and password from the manager, the DNS of the tunnel set at up and down."""

import re
import subprocess
import time
from collections.abc import Iterator

from .. import conf, events, files, need, paths, shell
from ..secret import Secret
from ..settings import values
from ..shell import run
from . import Refused, keep, switched
from .render import domain
from .tunnel import ROOM, STATE, dns_off, dns_on, say

UP = ROOM / "openvpn.up"
AUTH_REFUSED = ROOM / "openvpn.authfail"
SERVICE = "openthinrdp-vpn.service"
PROFILE, ACCOUNT = Secret("vpn-openvpn.conf"), Secret("vpn-openvpn.auth")
# every option of openvpn(8) that runs a program, loads code, writes a file or takes the output away from the service
RUNS = frozenset(
    [
        "script-security",
        "up",
        "down",
        "up-restart",
        "route-up",
        "route-pre-down",
        "ipchange",
        "iproute",
        "dns-updown",
        "tls-verify",
        "tls-export-cert",
        "tls-crypt-v2-verify",
        "auth-user-pass-verify",
        "client-connect",
        "client-disconnect",
        "client-crresponse",
        "learn-address",
        "plugin",
        "engine",
        "providers",
        "pkcs11-providers",
        "config",
        "cd",
        "chroot",
        "tmp-dir",
        "daemon",
        "inetd",
        "syslog",
        "log",
        "log-append",
        "status",
        "writepid",
        "genkey",
        "ifconfig-pool-persist",
        "replay-persist",
        "port-share",
    ]
)
# "setenv" gives a variable to the scripts too, and bash runs what is in some (BASH_ENV): only those of client profiles
VARIABLES = re.compile(r"FORWARD_COMPATIBLE|CLIENT_CERT|SERVER_POLL_TIMEOUT|PUSH_PEER_INFO|GENERIC_CONFIG|(UV|IV)_\w+")
WORD = re.compile(r"""\s*(?:"((?:\\.|[^"\\])*)"|'([^']*)'|((?:\\.|[^\s\\#;"'])(?:\\.|[^\s\\])*))""", re.ASCII)


def stop() -> None:
    active = shell.code("systemctl", "is-active", "-q", SERVICE) not in (3, 4)  # not said is not stopped
    stopped = False
    if active:
        stopped = shell.checked(run("systemctl", "stop", SERVICE))
    if active or UP.exists():
        dns_off()
    UP.unlink(missing_ok=True)
    if active and stopped:
        events.event("VPN: OpenVPN stopped")


def start(settings: conf.Layers) -> None:
    if not need.install("openvpn"):
        say("openvpn: openvpn could not be installed (no Internet?)")
        return
    if PROFILE.unreadable() or ACCOUNT.unreadable():
        say("openvpn: profile or password not readable from the TPM")
        return
    if not PROFILE.read():
        say("openvpn: no profile (send it from the manager: VPN profile...)")
        return
    # routes and DNS are options of the openvpn command: changed, the tunnel is made again
    wanted, kept = f"{settings.get('VPN_ROUTES')}|{settings.get('VPN_DNS')}", ROOM / "openvpn.sig"
    active = shell.active(SERVICE)
    if active and files.read(kept) == wanted:
        return
    if not (active or AUTH_REFUSED.exists()):
        say("openvpn: connecting")
    # kept once systemd has taken it: else the next apply would believe the tunnel is as wanted
    if shell.checked(run("systemctl", "restart" if active else "start", "--no-block", SERVICE)):
        files.write(kept, wanted)


def check(settings: conf.Layers) -> None:
    if not switched() and (kept := (files.read(UP) or "").split()):  # DHCP wrote resolv.conf again
        dns_on(kept[0], kept[1:], domain(settings))


def status(_settings: conf.Layers) -> str:
    return "openvpn: up" if UP.exists() else files.value(STATE) or "openvpn: down"


# --- what the service runs --------------------------------------------------------------------------------------------
def command(settings: conf.Layers) -> list[str]:
    account = ["--auth-user-pass", str(ACCOUNT.path())] if ACCOUNT.read() else []
    routes = []
    for network in values.routes(settings.get("VPN_ROUTES")):
        routes += ["--route", str(network.network_address), str(network.netmask)]
    script = f"{paths.HOME}/run net.vpn openvpn-"
    return [
        "openvpn",
        "--config",
        str(PROFILE.path()),
        *account,
        *routes,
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


def serve(settings: conf.Layers) -> int:
    """openthinrdp-vpn.service: openvpn, and what it says."""
    if not PROFILE.read():
        return 1
    # user or password refused: the next try in an hour, or as soon as the manager sends them again. Tried again every
    # 15 s (the service restarts) a wrong password would lock the account on a server that checks a domain
    if AUTH_REFUSED.exists():
        when = time.strftime("%H:%M", time.localtime(time.time() + 3600))
        say(
            f"openvpn: user or password refused by the server, next try {when} (send them again from the "
            "manager: VPN profile...)"
        )
        time.sleep(3600)
        AUTH_REFUSED.unlink(missing_ok=True)
    with subprocess.Popen(
        command(settings), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace"
    ) as tunnel:
        assert tunnel.stdout
        for line in tunnel.stdout:
            print(line, end="", flush=True)
            if "AUTH_FAILED" in line:
                AUTH_REFUSED.touch()
                events.event("VPN: OpenVPN user or password refused by the server: next try in an hour")
    return tunnel.returncode


def turned(settings: conf.Layers, up: bool, environment: dict[str, str]) -> None:
    """Called by openvpn when the tunnel is up or down, with what the server pushes in the environment."""
    if not up:
        dns_off()
        UP.unlink(missing_ok=True)
        say("openvpn: down, reconnecting")
        events.event("VPN: OpenVPN disconnected")
        return
    pushed = (environment.get(f"foreign_option_{n}", "").split() for n in range(1, 31))
    servers = settings.get("VPN_DNS").split() or [
        words[2] for words in pushed if words[:2] == ["dhcp-option", "DNS"] and len(words) > 2
    ]
    device = environment.get("dev", "tun0")
    dns_on(device, servers, domain(settings))
    files.write(UP, " ".join([device, *servers]))
    say("openvpn: up")
    events.event(f"VPN: OpenVPN connected ({device}, {environment.get('ifconfig_local', '?')})")


# --- what the manager sends -------------------------------------------------------------------------------------------
def _options(sent: str) -> Iterator[list[str]]:
    """The words of each line as openvpn reads them: in quotes, with a backslash before any character, "--" before the
    name, "setenv opt" before an option it may not know."""
    for line in sent.split("\n"):
        found, at = [], 0
        while word := WORD.match(line, at):
            quoted, plain, bare = word.groups()
            found.append(plain if plain is not None else re.sub(r"\\(.)", r"\1", quoted or bare or ""))
            at = word.end()
        while found[:2] == ["setenv", "opt"]:
            found = found[2:]
        if found:
            yield [found[0].removeprefix("--").lower(), *found[1:]]


def _refused(name: str, *rest: str) -> bool:
    if name == "setenv":
        return not (rest and VARIABLES.fullmatch(rest[0]))
    return name in RUNS or name.startswith("management")


def _restart(settings: conf.Layers) -> None:
    AUTH_REFUSED.unlink(missing_ok=True)
    if settings.get("VPN") == "openvpn":
        shell.checked(run("systemctl", "restart", "--no-block", SERVICE))


def profile(settings: conf.Layers, sent: str) -> str:
    options = list(_options(sent.lstrip("\ufeff")))
    if not any(name in ("remote", "client") for name, *_ in options):
        raise Refused("not an OpenVPN client profile (no remote or client line)")
    if refused := next((" ".join(option[:2]) for option in options if _refused(*option)), ""):
        raise Refused(f"the profile runs commands or writes files ({refused[:80]}): remove those lines")
    keep(PROFILE, sent)
    remote = next((":".join(option[1:3]) for option in options if option[0] == "remote"), "")
    events.event(f"VPN: OpenVPN profile received from the manager ({remote})")
    _restart(settings)
    if settings.get("VPN") == "openvpn":  # the first profile: the service is not running yet
        say("openvpn: connecting")  # not "no profile" any more, said before it was here
        start(settings)
    return "profile"


def account(settings: conf.Layers, sent: str) -> str:
    lines = files.lines(sent)[:2]
    if len(lines) < 2 or not lines[0]:
        raise Refused("two lines are needed: user and password")
    keep(ACCOUNT, "\n".join(lines) + "\n")
    events.event("VPN: OpenVPN user and password received from the manager")
    _restart(settings)
    return "auth"
