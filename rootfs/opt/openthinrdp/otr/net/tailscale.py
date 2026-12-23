"""Tailscale: no server to set, the device signs in once with the link the settings show (opened on a phone)."""

import contextlib
import json
import re
import shutil
import socket
import urllib.request
from pathlib import Path

from .. import events, files, paths, shell
from . import run

STATE = Path("/run/openthinrdp-tailscale")  # its state for the settings screen: "kind data"
KEY = Path("/usr/share/keyrings/tailscale-archive-keyring.gpg")
LIST = Path("/etc/apt/sources.list.d/tailscale.list")
ORIGIN = Path("/etc/apt/apt.conf.d/54openthinrdp-tailscale")
FINGERPRINT = "2596A99EAAB33821893C0A79458CA832957F5868"


def _state() -> dict[str, str]:
    try:
        return json.loads(run("tailscale", "status", "--json").stdout)
    except ValueError:
        return {}


def line() -> str:
    """notinstalled | up ADDRESS | signin LINK | down | other STATE"""
    if not shutil.which("tailscale"):
        return "notinstalled"
    found = _state()
    match found.get("BackendState", ""):
        case "Running":
            return f"up {run('tailscale', 'ip', '-4').stdout.partition(chr(10))[0]}"
        case "NeedsLogin":  # the link comes from the local service: only what a link is made of
            return f"signin {re.sub(r'[^A-Za-z0-9:/._~?&=%+#-]', '', found.get('AuthURL', ''))}"
        case "":
            return "down"
        case other:
            return f"other {re.sub(r'[^A-Za-z0-9 ._-]', '', other)[:40]}"


def status() -> str:
    kind, _, data = line().partition(" ")
    said = {
        "notinstalled": "not installed (no Internet when it was turned on: it installs at the next try)",
        "up": f"up {data}",
        "signin": f"sign in at {data or '(link not ready yet)'}",
        "other": data,
    }
    return f"tailscale: {said.get(kind, kind)}"


def _write(line: str) -> None:
    """For the kiosk only: the sign-in link lets who holds it add a device to the account while it is valid."""
    files.write(STATE, line + "\n", 0o640)
    with contextlib.suppress(LookupError, PermissionError):
        shutil.chown(STATE, group=paths.KIOSK_USER)


def install() -> None:
    """Not in the image (few use it): from its signed repository, the key only when it is the one of Tailscale."""
    if shutil.which("tailscale"):
        return
    _write("installing")
    release = re.search(r"^VERSION_CODENAME=([a-z]+)$", files.read(Path("/etc/os-release")) or "", re.MULTILINE)
    codename = release[1] if release else "trixie"
    why = ""
    try:
        with urllib.request.urlopen(
            f"https://pkgs.tailscale.com/stable/debian/{codename}.noarmor.gpg", timeout=120
        ) as answer:
            KEY.write_bytes(answer.read())
        if run("python3", str(paths.HOME / "lib/pgp-fpr.py"), str(KEY)).stdout.strip() != FINGERPRINT:
            KEY.unlink()
            raise OSError("not the key of Tailscale")
        LIST.write_text(f"deb [signed-by={KEY}] https://pkgs.tailscale.com/stable/debian {codename} main\n")
        why = shell.call(
            "common apt",
            'apt_update now && w=$(apt_fits tailscale); [ -n "$w" ] || apt_install tailscale >&2; printf %s "$w"',
        ).stdout.decode()
    except OSError as e:
        why = str(e)
    if shutil.which("tailscale"):
        ORIGIN.write_text('Unattended-Upgrade::Origins-Pattern {\n        "site=pkgs.tailscale.com";\n};\n')
        events.event("Tailscale installed")
    else:
        events.event(f"Tailscale could not be installed ({why or 'no Internet, or no package for this processor'})")


def up() -> None:
    install()
    if shutil.which("tailscale"):
        run("systemctl", "enable", "--now", "tailscaled.service")
        # not signed in yet: "up" asks the service for a sign-in link and waits; 10 s are enough for the link
        if _state().get("BackendState") != "Running":
            run("timeout", "15", "tailscale", "up", f"--hostname={socket.gethostname()}", "--timeout=10s")
    _write(line())


def check() -> None:
    """At every report: nothing to start while the tailnet is up."""
    active = shutil.which("tailscale") and run("systemctl", "is-active", "-q", "tailscaled.service").returncode == 0
    if active and _state().get("BackendState") == "Running":
        _write(line())
    else:
        up()


def down() -> None:
    if shutil.which("tailscale"):
        if run("systemctl", "is-active", "-q", "tailscaled.service").returncode == 0:
            run("tailscale", "down")
            run("systemctl", "disable", "--now", "tailscaled.service")
        if shell.call("common apt", "apt_purge tailscale >&2").returncode == 0:
            for file in (LIST, KEY, ORIGIN):
                file.unlink(missing_ok=True)
            events.event("Tailscale removed (turned off)")
    STATE.unlink(missing_ok=True)
