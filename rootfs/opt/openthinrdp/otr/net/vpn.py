"""The VPN of the device (VPN=wireguard|openvpn|tailscale|off), for devices outside the office: the broker, the folder and
the DNS of the office through the tunnel. vpn.sh, root.
    vpn apply         the tunnel as the settings say (apply.sh)
    vpn check         every 5 minutes (report.sh): the WireGuard server looked up again when the tunnel is silent
    vpn status | pubkey
    vpn profile       the OpenVPN profile on stdin (the manager, over SSH: it holds secrets and never goes through the folder)
    vpn auth          its user and password, two lines on stdin (the manager, over SSH)
    vpn psk           the WireGuard pre-shared key on stdin, empty = none (the manager, over SSH)
    vpn openvpn-run | openvpn-up | openvpn-down       openthinrdp-vpn.service and the scripts openvpn calls
WireGuard is a .netdev and a .network of networkd: the private key is made on the device and never leaves it (a secret), its
public key goes to the report. OpenVPN and Tailscale are their own services; the DNS of the tunnel is resolved's (resolvectl).
"""
import contextlib
import fcntl
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

from .. import conf, events, files, paths, shell
from . import SYS, forget_secret, host_port, run, secret_path, store_secret, switched
from .render import WG, Get, domain, wireguard

NETDEV = Path("/run/systemd/network/40-otr-wg.netdev")        # in memory: it holds the keys
NETWORK = NETDEV.with_suffix(".network")
ROOM = Path("/run/openthinrdp/vpn")
STATE, UP, REFUSED = ROOM / "state", ROOM / "openvpn.up", ROOM / "openvpn.authfail"
SERVICE = "openthinrdp-vpn.service"


def _say(text: str) -> None:
    files.write(STATE, text + "\n")


@contextlib.contextmanager
def lock(wait: float) -> Iterator[bool]:
    """One run at a time on the tunnel; False when another still holds it after WAIT seconds: nothing piles up behind it."""
    ROOM.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(ROOM / "lock", "w", encoding="ascii") as f:
        end = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= end:
                    yield False
                    return
                time.sleep(0.2)
        yield True


# --- the DNS of the tunnel ------------------------------------------------------------------------------------------
# Until a device is switched to resolved (migrate.py) the tunnel's servers go in front of resolv.conf instead
RESOLV = Path("/etc/resolv.conf")
RESOLV_BEFORE = ROOM / "resolv.before"
OURS = "# OpenThinRDP VPN"


def _write_resolv(text: str) -> None:
    fixed = "i" in run("lsattr", "-d", str(RESOLV)).stdout[:20]        # immutable with DNS servers in the settings
    if fixed:
        run("chattr", "-i", str(RESOLV))
    try:
        files.write(RESOLV, text)
    except OSError:
        RESOLV.write_bytes(files.to_bytes(text))                       # a mount point: in place
    if fixed:
        run("chattr", "+i", str(RESOLV))


def dns_on(device: str, servers: list[str], search: str) -> None:
    if not servers:
        return
    if switched():
        run("resolvectl", "dns", device, *servers)
        run("resolvectl", "domain", device, *filter(None, (search,)))
        return
    now = files.read(RESOLV) or ""
    if not now.startswith(OURS):
        files.write(RESOLV_BEFORE, now)
    words = [line.split() for line in (files.read(RESOLV_BEFORE) or "").split("\n")]
    names = dict.fromkeys([*servers, *(w[1] for w in words if w[:1] == ["nameserver"])])
    domains = dict.fromkeys(filter(None, [search, *(d for w in words if w[:1] == ["search"] for d in w[1:])]))
    text = "\n".join([OURS, *([f"search {' '.join(domains)}"] if domains else []), *(f"nameserver {n}" for n in list(names)[:3]), ""])
    if text != now:
        _write_resolv(text)


def dns_off() -> None:
    """With resolved the servers of a tunnel go with its interface."""
    if (files.read(RESOLV) or "").startswith(OURS) and (before := files.read(RESOLV_BEFORE)) is not None:
        _write_resolv(before)
    RESOLV_BEFORE.unlink(missing_ok=True)


# --- WireGuard --------------------------------------------------------------------------------------------------------
def _linked() -> bool:
    return (SYS / WG).exists()


def _public(private: str) -> str:
    return run("wg", "pubkey", stdin=private + "\n").stdout.strip()


def _private_key() -> str:
    """Made the first time."""
    if found := (files.read(secret_path("vpn-wg.key")) or "").strip():
        return found
    made = run("wg", "genkey").stdout.strip()
    if not made or not store_secret("vpn-wg.key", made + "\n"):
        return ""
    events.event(f"VPN: WireGuard key of this device made, public key {_public(made)}")
    return made


def _endpoint(server: str) -> str:
    """address:port of a "name[:port]", "" when the name is not found."""
    host, port = host_port(server, 51820)
    try:
        return f"{socket.getaddrinfo(host, port, socket.AF_INET)[0][4][0]}:{port}"
    except OSError:
        return ""


def wg_down() -> None:
    if not (_linked() or NETDEV.exists()):
        return
    NETDEV.unlink(missing_ok=True)
    NETWORK.unlink(missing_ok=True)
    run("ip", "link", "del", WG)
    run("networkctl", "reload")
    dns_off()
    events.event("VPN: WireGuard tunnel down")


def wg_up(get: Get) -> None:
    server = get("VPN_SERVER")
    if not (server and get("VPN_SERVER_KEY") and get("VPN_ADDRESS")):
        _say("wireguard: VPN_SERVER, VPN_SERVER_KEY and VPN_ADDRESS are needed")
        wg_down()
        return
    # not in the image: installed the first time this VPN is chosen
    if not shutil.which("wg") and run(str(paths.HOME / "need.sh"), "wireguard").returncode:
        _say("wireguard: wireguard-tools could not be installed (no Internet?)")
        return
    # a tunnel made by a version before this one stays as it is until the switch to networkd
    if not switched() and _linked() and not NETDEV.exists():
        return
    if not (private := _private_key()):
        _say("wireguard: key not made")
        return
    if not (endpoint := _endpoint(server)):
        _say(f"wireguard: {server} not resolved (DNS)")
        return
    netdev, network = wireguard(get, private, (files.read(secret_path("vpn-wg.psk")) or "").strip(), endpoint)
    changed = files.read(NETDEV) != netdev or not _linked()
    NETDEV.parent.mkdir(parents=True, exist_ok=True)
    files.write(NETDEV, netdev, 0o640)
    shutil.chown(NETDEV, group="systemd-network")
    files.write(NETWORK, network)
    if changed:          # networkd does not change a device it has made: it is made again
        run("ip", "link", "del", WG)
        events.event(f"VPN: WireGuard tunnel to {server} ({endpoint}), address {get('VPN_ADDRESS')}")
    run("systemctl", "start", "systemd-networkd.service")
    run("networkctl", "reload")
    _say("wireguard: up")
    if not switched():
        dns_on(WG, get("VPN_DNS").split(), domain(get))


def _handshake() -> int:
    """When the server last answered, 0 = never."""
    found = run("wg", "show", WG, "latest-handshakes").stdout.split()
    return int(found[1]) if len(found) > 1 else 0


def wg_status(get: Get) -> str:
    if not _linked():
        return (files.read(STATE) or "wireguard: down").strip()
    if not (last := _handshake()):
        return f"wireguard: no answer from {get('VPN_SERVER')} yet (is this device a peer of the server?)"
    shared = files.read(secret_path("vpn-wg.psk"))
    kind = "post-quantum (pre-shared key)" if shared else "classic key exchange (no pre-shared key)"
    return f"wireguard: up, last handshake {int(time.time()) - last} s ago, {kind}"


def wg_check(get: Get) -> None:
    if not _linked():
        wg_up(get)
        return
    # silent for 3 minutes: the server's address may have changed (dynamic DNS)
    if time.time() - _handshake() > 180:
        now = _endpoint(get("VPN_SERVER"))
        if now and f"Endpoint={now}\n" not in (files.read(NETDEV) or ""):
            wg_up(get)
            events.event(f"VPN: WireGuard server now at {now}")
    if not switched():
        dns_on(WG, get("VPN_DNS").split(), domain(get))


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
        _say("openvpn: openvpn could not be installed (no Internet?)")
        return
    if not files.read(secret_path("vpn-openvpn.conf")):
        _say("openvpn: no profile (send it from the manager: VPN profile...)")
        return
    # routes and DNS are options of the openvpn command: changed, the tunnel is made again
    wanted, kept = f"{get('VPN_ROUTES')}|{get('VPN_DNS')}", ROOM / "openvpn.sig"
    active = _active(SERVICE)
    if active and files.read(kept) == wanted:
        return
    files.write(kept, wanted)
    if not (active or REFUSED.exists()):
        _say("openvpn: connecting")
    run("systemctl", "restart" if active else "start", "--no-block", SERVICE)


def openvpn_command(get: Get, profile: Path, auth: Path) -> list[str]:
    command = ["openvpn", "--config", str(profile)]
    if files.read(auth):
        command += ["--auth-user-pass", str(auth)]
    for route in re.findall(r"[^ ,;]+", get("VPN_ROUTES")):
        network = ipaddress.ip_network(route, strict=False)
        command += ["--route", str(network.network_address), str(network.netmask)]
    script = f"{paths.HOME}/vpn.sh openvpn-"
    return command + ["--auth-nocache", "--auth-retry", "none", "--script-security", "2", "--up", script + "up",
                      "--down", script + "down", "--down-pre", "--status", str(ROOM / "openvpn.status"), "30"]


def ovpn_run(get: Get) -> int:
    profile = secret_path("vpn-openvpn.conf")
    if not files.read(profile):
        return 1
    # user or password refused: the next try in an hour, or as soon as the manager sends them again. Tried again every 15 s
    # (the service restarts) a wrong password would lock the account on a server that checks a domain
    if REFUSED.exists():
        when = time.strftime("%H:%M", time.localtime(time.time() + 3600))
        _say(f"openvpn: user or password refused by the server, next try {when} (send them again from the manager: VPN profile...)")
        time.sleep(3600)
        REFUSED.unlink(missing_ok=True)
    command = openvpn_command(get, profile, secret_path("vpn-openvpn.auth"))
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace") as tunnel:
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
        _say("openvpn: down, reconnecting")
        events.event("VPN: OpenVPN disconnected")
        return
    pushed = (environment.get(f"foreign_option_{n}", "").split() for n in range(1, 31))
    servers = get("VPN_DNS").split() or [w[2] for w in pushed if w[:2] == ["dhcp-option", "DNS"] and len(w) > 2]
    dns_on(environment.get("dev", "tun0"), servers, domain(get))
    files.write(UP, " ".join([environment.get("dev", "tun0"), *servers]))
    _say("openvpn: up")
    events.event(f"VPN: OpenVPN connected ({environment.get('dev')}, {environment.get('ifconfig_local', '?')})")


def ovpn_check(get: Get) -> None:
    if not switched() and (kept := (files.read(UP) or "").split()):      # DHCP wrote resolv.conf again
        dns_on(kept[0], kept[1:], domain(get))


# --- Tailscale: no server to set, the device signs in once with the link the settings show (opened on a phone) ----------
TAILSCALE = Path("/run/openthinrdp-tailscale")        # its state for the settings screen: "kind data"
TAILSCALE_KEY = Path("/usr/share/keyrings/tailscale-archive-keyring.gpg")
TAILSCALE_LIST = Path("/etc/apt/sources.list.d/tailscale.list")
TAILSCALE_ORIGIN = Path("/etc/apt/apt.conf.d/54openthinrdp-tailscale")
TAILSCALE_FINGERPRINT = "2596A99EAAB33821893C0A79458CA832957F5868"


def _tailscale() -> dict[str, str]:
    try:
        return json.loads(run("tailscale", "status", "--json").stdout)
    except ValueError:
        return {}


def ts_line() -> str:
    """notinstalled | up ADDRESS | signin LINK | down | other STATE"""
    if not shutil.which("tailscale"):
        return "notinstalled"
    found = _tailscale()
    match found.get("BackendState", ""):
        case "Running":
            return f"up {run('tailscale', 'ip', '-4').stdout.partition(chr(10))[0]}"
        case "NeedsLogin":       # the link comes from the local service: only what a link is made of
            return f"signin {re.sub(r'[^A-Za-z0-9:/._~?&=%+#-]', '', found.get('AuthURL', ''))}"
        case "":
            return "down"
        case other:
            return f"other {re.sub(r'[^A-Za-z0-9 ._-]', '', other)[:40]}"


def ts_status() -> str:
    kind, _, data = ts_line().partition(" ")
    said = {"notinstalled": "not installed (no Internet when it was turned on: it installs at the next try)",
            "up": f"up {data}", "signin": f"sign in at {data or '(link not ready yet)'}", "other": data}
    return f"tailscale: {said.get(kind, kind)}"


def _ts_write(line: str) -> None:
    """For the kiosk only: the sign-in link lets who holds it add a device to the account while it is valid."""
    files.write(TAILSCALE, line + "\n", 0o640)
    with contextlib.suppress(LookupError, PermissionError):
        shutil.chown(TAILSCALE, group=paths.KIOSK_USER)


def ts_install() -> None:
    """Not in the image (few use it): from its signed repository, the key only when it is the one of Tailscale."""
    if shutil.which("tailscale"):
        return
    _ts_write("installing")
    release = re.search(r"^VERSION_CODENAME=([a-z]+)$", files.read(Path("/etc/os-release")) or "", re.MULTILINE)
    codename = release[1] if release else "trixie"
    why = ""
    try:
        with urllib.request.urlopen(f"https://pkgs.tailscale.com/stable/debian/{codename}.noarmor.gpg", timeout=120) as answer:
            TAILSCALE_KEY.write_bytes(answer.read())
        if run("python3", str(paths.HOME / "lib/pgp-fpr.py"), str(TAILSCALE_KEY)).stdout.strip() != TAILSCALE_FINGERPRINT:
            TAILSCALE_KEY.unlink()
            raise OSError("not the key of Tailscale")
        TAILSCALE_LIST.write_text(f"deb [signed-by={TAILSCALE_KEY}] https://pkgs.tailscale.com/stable/debian {codename} main\n")
        why = shell.call("common apt", 'apt_update now && w=$(apt_fits tailscale); [ -n "$w" ] || apt_install tailscale >&2; '
                         'printf %s "$w"').stdout.decode()
    except OSError as e:
        why = str(e)
    if shutil.which("tailscale"):
        TAILSCALE_ORIGIN.write_text('Unattended-Upgrade::Origins-Pattern {\n        "site=pkgs.tailscale.com";\n};\n')
        events.event("Tailscale installed")
    else:
        events.event(f"Tailscale could not be installed ({why or 'no Internet, or no package for this processor'})")


def ts_up() -> None:
    ts_install()
    if shutil.which("tailscale"):
        run("systemctl", "enable", "--now", "tailscaled.service")
        # not signed in yet: "up" asks the service for a sign-in link and waits; 10 s are enough for the link
        if _tailscale().get("BackendState") != "Running":
            run("timeout", "15", "tailscale", "up", f"--hostname={socket.gethostname()}", "--timeout=10s")
    _ts_write(ts_line())


def ts_down() -> None:
    if shutil.which("tailscale"):
        if _active("tailscaled.service"):
            run("tailscale", "down")
            run("systemctl", "disable", "--now", "tailscaled.service")
        if shell.call("common apt", "apt_purge tailscale >&2").returncode == 0:
            for file in (TAILSCALE_LIST, TAILSCALE_KEY, TAILSCALE_ORIGIN):
                file.unlink(missing_ok=True)
            events.event("Tailscale removed (turned off)")
    TAILSCALE.unlink(missing_ok=True)


# --- what the settings say --------------------------------------------------------------------------------------------
def apply(settings: conf.Layers) -> int:
    with lock(float(os.environ.get("OTR_LOCK_WAIT", "300"))) as mine:
        if not mine:
            events.event("VPN: the lock of the tunnel was not released in time, gave up")
            return 1
        kind, get = settings.get("VPN"), settings.get
        if kind != "tailscale":
            ts_down()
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
                ts_up()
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
                    ts_up()


def status(get: Get) -> str:
    match get("VPN"):
        case "wireguard":
            return wg_status(get)
        case "openvpn":
            return "openvpn: up" if UP.exists() else (files.read(STATE) or "openvpn: down").strip()
        case "tailscale":
            return ts_status()
    return "off"


# --- what the manager sends -------------------------------------------------------------------------------------------
class Refused(Exception):
    """What is wrong with what was sent."""


# every option of openvpn(8) that runs a program, loads code or writes a file; a line can name it with "--" and in quotes
RUNS = re.compile(r"""^[ \t]*["']?(--)?(script-security|up|down|up-restart|route-up|route-pre-down|ipchange|iproute|tls-verify|"""
                  r"""tls-export-cert|auth-user-pass-verify|client-connect|client-disconnect|learn-address|plugin|management[a-z-]*|"""
                  r"""daemon|inetd|log|log-append|writepid|cd|chroot|status|config|tmp-dir|engine|providers|pkcs11-providers|"""
                  r"""ifconfig-pool-persist)["']?([ \t]|$)""", re.MULTILINE | re.IGNORECASE)


def _restart_openvpn(get: Get) -> None:
    REFUSED.unlink(missing_ok=True)
    if get("VPN") == "openvpn":
        run("systemctl", "restart", "--no-block", SERVICE)


def profile(get: Get, sent: str) -> str:
    if not re.search(r"^[ \t]*(remote|client)([ \t]|$)", sent, re.MULTILINE):
        raise Refused("not an OpenVPN client profile (no remote or client line)")
    if RUNS.search(sent):
        raise Refused("the profile runs commands or writes files (script-security, up/down, iproute, plugin...): remove those lines")
    store_secret("vpn-openvpn.conf", sent)
    remote = re.search(r"^[ \t]*remote[ \t]+(\S+)[ \t]*(\S*)", sent, re.MULTILINE)
    events.event(f"VPN: OpenVPN profile received from the manager ({':'.join(remote.groups()) if remote else ''})")
    _restart_openvpn(get)
    if get("VPN") == "openvpn":                  # the first profile: the service is not running yet
        ovpn_start(get)
    return "profile"


def auth(get: Get, sent: str) -> str:
    lines = sent.split("\n")[:2]
    if len(lines) < 2 or not lines[0]:
        raise Refused("two lines are needed: user and password")
    store_secret("vpn-openvpn.auth", "\n".join(lines) + "\n")
    events.event("VPN: OpenVPN user and password received from the manager")
    _restart_openvpn(get)
    return "auth"


def psk(get: Get, sent: str) -> str:
    """Mixed into every handshake it keeps the tunnel safe from a future quantum computer; the server must have the same."""
    key = "".join(sent.split("\n")[0].split())
    if not key:
        forget_secret("vpn-wg.psk")
        events.event("VPN: WireGuard pre-shared key taken away by the manager")
    elif re.fullmatch(r"[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=", key):
        store_secret("vpn-wg.psk", key + "\n")
        events.event("VPN: WireGuard pre-shared key received from the manager (post-quantum)")
    else:
        raise Refused("not a WireGuard key (44 characters of base64)")
    if get("VPN") == "wireguard":
        with lock(300) as mine:
            if mine:
                wg_up(get)
    return "psk"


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
                print(_public(private))
        case ["profile" | "auth" | "psk" as what]:
            receive, limit = SENT[what]
            sent = sys.stdin.buffer.read(limit).decode(errors="replace").removeprefix("\ufeff").replace("\r", "")
            try:
                print(f"OK={receive(get, sent)}")
            except Refused as why:
                print(f"ERROR={why}")
                return 1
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
