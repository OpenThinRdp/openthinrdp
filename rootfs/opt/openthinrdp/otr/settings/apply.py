"""The settings just saved put to use: the secrets, the name of the device, then the programs that apply the rest."""
import re
import socket
import subprocess
from pathlib import Path

from .. import events, files, net, paths, shell
from ..net import wifi as net_wifi
from .check import Check
from .device import LIBRARIES

HOSTS = Path("/etc/hosts")
PROGRAMS = (("browser-policy.sh",), ("schedule.sh", "alarm"), ("apply.sh", "now"))      # the alarm at once with the new times


def secret_mode() -> str:
    return shell.call(LIBRARIES, "secret_mode").stdout.decode().strip()


def wifi(keys: dict[str, str]) -> bool:
    """The file of wpa_supplicant, with the keys typed now."""
    return net_wifi.update({n.lstrip("_") or "1": key for n, key in keys.items()})


def split_account(user: str, domain: str) -> tuple[str, str]:
    r"""DOMAIN\user and user@domain are split, and their domain wins."""
    if "\\" in user:
        domain, user = user.split("\\", 1)
    elif "@" in user:
        user, domain = user.split("@", 1)
    return user, domain


def account_file(user: str, password: str, domain: str) -> str:
    """The credentials file of mount.cifs."""
    return f"username={user}\npassword={password}\n" + (f"domain={domain}\n" if domain else "")


def secrets(check: Check) -> list[str]:
    """The secrets that could not be written."""
    kept = {}
    password = check.given.get("EAP_PASSWORD", "")
    if password and password != check.device.eap_password:
        kept["eap-password"] = net.store_secret("eap-password", password + "\n")
    kept["wifi"] = wifi(check.wifi_keys)
    if user := check.values["MGMT_USER"]:
        name, domain = split_account(user, check.values["DOMAIN"])
        login = account_file(name, check.given.get("MGMT_PASSWORD") or check.device.folder_password, domain)
        if login != check.device.folder_login:
            kept["smb.cred"] = net.store_secret("smb.cred", login)
    return [name for name, done in kept.items() if not done]


def host_name(name: str, domain: str) -> None:
    if socket.gethostname() != name:
        done = subprocess.run(["hostnamectl", "set-hostname", name], stderr=subprocess.DEVNULL, check=False).returncode == 0
        try:
            if not done:
                socket.sethostname(name)
        except OSError as e:
            events.event(f"settings: the name of this device could not be changed to {name}: {e.strerror}")
    full = f"{name}.{domain.lower()}\t{name}" if "." in domain else name
    line, old = f"127.0.1.1\t{full}", files.read(HOSTS) or ""
    new = re.sub(r"^127\.0\.1\.1.*$", lambda _: line, old, flags=re.MULTILINE)
    if line not in new.split("\n"):
        new = f"{old}{'' if old.endswith(chr(10)) or not old else chr(10)}{line}\n"
    if new != old:
        HOSTS.write_bytes(files.to_bytes(new))


def everything(check: Check) -> list[str]:
    """The secrets and the programs that failed: the settings are saved all the same."""
    failed = secrets(check)
    host_name(check.values["HOSTNAME"], check.values["DOMAIN"])
    return failed + [name for name, *args in PROGRAMS if subprocess.run([paths.HOME / name, *args], check=False).returncode]
