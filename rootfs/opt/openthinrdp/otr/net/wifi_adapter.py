"""The Wi-Fi adapter: the networks it hears, stopped and started, a password tried, one network preferred."""

import re
import tempfile
import time
from pathlib import Path

from .. import events, files, shell
from ..shell import run
from . import address, renew, switched
from .render import hexed, wpa

WPA_CLI = ("wpa_cli", "-p", "/run/wpa_supplicant", "-i")
WAIT_ONLINE = "/usr/lib/systemd/systemd-networkd-wait-online"
# what a network asks for, by the first line of iw that tells
SECURITY = (
    ("eap", r"Authentication suites:.*802\.1X"),
    ("psk", r"^[ \t]+(RSN|WPA):"),
    ("wep", r"capability:.*Privacy"),
)


def shown_name(said: str) -> str:
    """iw and wpa_cli write every byte that is not printable ASCII as \\xNN, wpa_cli a quote and a backslash behind a
    backslash; a name that is not text stays as said."""

    def byte(found: re.Match[bytes]) -> bytes:
        return bytes([int(found[1][1:], 16)]) if len(found[1]) > 1 else found[1]

    raw = re.sub(rb"""\\(x[0-9a-f]{2}|["\\])""", byte, files.to_bytes(said))
    name = raw.decode(files.ENCODING, files.ERRORS)
    return name if name.isprintable() else said


def parse_scan(text: str) -> list[tuple[int, str, str]]:
    """(signal, security, name) from "iw dev X scan", strongest first; hidden networks out."""

    def found(pattern: str, block: str) -> str:
        match = re.search(pattern, block, re.MULTILINE)
        return match[1] if match else ""

    best: dict[str, tuple[int, str]] = {}
    for block in re.split(r"^BSS [0-9a-f:]{17}", text, flags=re.MULTILINE)[1:]:
        name = shown_name(found(r"^[ \t]+SSID: (.+)$", block))
        if not name or re.fullmatch(r"(\\x00)+", name):
            continue
        signal = int(float(found(r"^[ \t]+signal: (-?[\d.]+)", block) or -100))
        security = next((kind for kind, pattern in SECURITY if re.search(pattern, block, re.MULTILINE)), "open")
        if name not in best or signal > best[name][0]:
            best[name] = signal, security
    return sorted(((signal, security, name) for name, (signal, security) in best.items()), key=lambda n: -n[0])


def scan(nic: str) -> int:
    run("ip", "link", "set", nic, "up")
    for _ in range(5):  # busy while the adapter is joining a network
        done = run("iw", "dev", nic, "scan")
        if done.returncode == 0:
            for network in parse_scan(done.stdout):
                print("%d\t%s\t%s" % network)
            return 0
        time.sleep(1)
    events.event(f"Wi-Fi: the search of networks failed 5 times: {done.stderr.strip()[-120:]}")
    return 3


def radio(nic: str, on: bool) -> None:
    """The Wi-Fi of the settings stopped or started."""
    if switched():
        shell.checked(run("systemctl", "restart" if on else "stop", f"openthinrdp-wifi@{nic}.service"))
    elif on:  # in a scope of its own: wpa_supplicant and the DHCP client outlive whatever started this
        run("systemd-run", "--scope", "--quiet", "--collect", "ifup", nic)
    else:
        run("timeout", "-s", "KILL", "20", "ifdown", "--force", nic)
        run("pkill", "-f", f"wpa_supplicant.*-i *{nic}( |$)")


def routable(nic: str, seconds: int) -> str:
    """Its address, waited for: "" when none came."""
    if switched():
        run(WAIT_ONLINE, f"--interface={nic}:routable", "--ipv4", f"--timeout={seconds}")
    else:
        for _ in range(seconds * 2):
            if address(nic):
                break
            time.sleep(0.5)
    return address(nic)


def try_key(nic: str, ssid: str, key: str, country: str) -> str:
    """ok, wrongkey, notfound or timeout, with a wpa_supplicant of its own and nothing written."""
    with tempfile.TemporaryDirectory(dir="/run") as private:
        room = Path(private)
        head = [f"ctrl_interface={room}/ctrl", *([f"country={country}"] if country else [])]
        files.write(room / "conf", wpa([[f"ssid={hexed(ssid)}", "scan_ssid=1", f"psk={key}"]], *head), 0o600)
        started = run(
            "wpa_supplicant",
            "-B",
            "-i",
            nic,
            "-D",
            "nl80211,wext",
            "-c",
            f"{room}/conf",
            "-f",
            f"{room}/log",
            "-P",
            f"{room}/pid",
        )
        if started.returncode:
            why = (started.stderr or started.stdout).strip()[-120:]
            events.event(f"Wi-Fi: wpa_supplicant could not be started: {why}")
            return "timeout"
        try:
            return _watch(room, nic)
        finally:
            if pid := files.value(room / "pid"):
                run("kill", pid)
                time.sleep(0.5)


def _watch(room: Path, nic: str) -> str:
    for _ in range(50):
        time.sleep(0.5)
        if "wpa_state=COMPLETED" in run("wpa_cli", "-p", f"{room}/ctrl", "-i", nic, "status").stdout:
            return "ok"
        log = files.read(room / "log") or ""
        if re.search("WRONG_KEY|pre-shared key may be incorrect|4-Way Handshake failed", log):
            return "wrongkey"
        if log.count("CTRL-EVENT-NETWORK-NOT-FOUND") >= 3:
            return "notfound"
    return "timeout"


def prefer(nic: str, ssid: str) -> str:
    """Several networks around: wpa_supplicant may join another one than the one chosen here. Then the chosen one first,
    the others enabled again at once (for when it goes away), and its own address. "" = no change needed."""
    cli = (*WPA_CLI, nic)
    for _ in range(20):
        if run(*cli, "status").returncode == 0:
            break
        time.sleep(0.5)

    def joined() -> bool:
        said = (line.strip() for line in run("iw", "dev", nic, "link").stdout.split("\n"))
        return any(line.startswith("SSID: ") and shown_name(line.removeprefix("SSID: ")) == ssid for line in said)

    listed = [line.split("\t") for line in run(*cli, "list_networks").stdout.split("\n")[1:]]
    number = next((f[0] for f in listed if len(f) > 1 and shown_name(f[1]) == ssid), "")
    if not number or joined():
        return ""
    run(*cli, "select_network", number)
    for _ in range(30):
        if joined():
            break
        time.sleep(0.5)
    run(*cli, "enable_network", "all")
    run("ip", "-4", "addr", "flush", "dev", nic, "scope", "global")
    renew(nic)
    return routable(nic, 20)
