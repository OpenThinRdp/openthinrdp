"""The settings just saved put to use: the secrets, the name of the device, then the programs that apply the rest."""
import re
import socket
import subprocess
import tempfile
from pathlib import Path

from .. import events, files, paths, shell
from .check import Check
from .device import LIBRARIES

HOSTS = Path("/etc/hosts")
PROGRAMS = (("browser-policy.sh",), ("schedule.sh", "alarm"), ("apply.sh", "now"))      # the alarm at once with the new times


def secret_mode() -> str:
    return shell.call(LIBRARIES, "secret_mode").stdout.decode().strip()


def keep_secret(name: str, text: str) -> bool:
    with tempfile.TemporaryDirectory() as private:                      # root alone reads it; nothing stays, whatever happens
        file = Path(private) / name
        file.write_bytes(files.to_bytes(text))
        return shell.call(LIBRARIES, 'secret_store "$1" "$2"', name, str(file)).returncode == 0


def wifi(keys: dict[str, str]) -> bool:
    """The file of wpa_supplicant, with the keys typed now."""
    code = """declare -A WIFI_NEWKEY; main=""
while IFS=' ' read -r n k; do if [ "$n" = 1 ]; then main=$k; else WIFI_NEWKEY[$n]=$k; fi; done
wifi_conf_update "$main" """
    return shell.call(LIBRARIES, code, stdin="".join(f"{n.lstrip('_') or 1} {key}\n" for n, key in keys.items())).returncode == 0


def folder_login(user: str, password: str, domain: str) -> str:
    r"""DOMAIN\user and user@domain are split, and their domain wins."""
    if "\\" in user:
        domain, user = user.split("\\", 1)
    elif "@" in user:
        user, domain = user.split("@", 1)
    return f"username={user}\npassword={password}\n" + (f"domain={domain}\n" if domain else "")


def secrets(check: Check) -> list[str]:
    """The secrets that could not be written."""
    kept = {}
    password = check.given.get("EAP_PASSWORD", "")
    if password and password != check.device.eap_password:
        (paths.ETC / "dot1x").mkdir(parents=True, exist_ok=True)
        kept["eap-password"] = keep_secret("eap-password", password + "\n")
    kept["wifi"] = wifi(check.wifi_keys)
    if user := check.values["MGMT_USER"]:
        login = folder_login(user, check.given.get("MGMT_PASSWORD") or check.device.folder_password, check.values["DOMAIN"])
        if login != check.device.folder_login:
            kept["smb.cred"] = keep_secret("smb.cred", login)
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
