"""The settings just saved put to use: the secrets, the name of the device, then the programs that apply the rest."""

import re
import socket
from pathlib import Path

from .. import events, files, paths, secret, shell
from ..net import wifi
from .check import Check

HOSTS = Path("/etc/hosts")
# the alarm by itself: "apply" sets it again only for a new time zone
PROGRAMS = (("browser",), ("schedule", "alarm"), ("apply", "now"))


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
        kept["eap-password"] = secret.EAP_PASSWORD.keep(password + "\n")
    password = check.given.get("PROXY_PASSWORD", "")
    if password and password != check.device.proxy_password:
        kept["proxy-password"] = secret.PROXY_PASSWORD.keep(password + "\n")
    elif not password and check.changed("PROXY") and "@" not in check.values["PROXY"]:  # no user to sign in any more
        secret.PROXY_PASSWORD.forget()
    kept["wifi"] = wifi.update(check.wifi_keys)
    if user := check.values["MGMT_USER"]:
        name, domain = split_account(user, check.values["DOMAIN"])
        typed = check.given.get("MGMT_PASSWORD")
        if not typed and secret.SMB.unreadable():  # written now it would hold no password
            kept["smb.cred"] = False
        elif (login := account_file(name, typed or check.device.folder_password, domain)) != check.device.folder_login:
            kept["smb.cred"] = secret.SMB.keep(login)
    elif check.saved("MGMT_USER"):  # taken away now: an account file of the image was never one of these
        secret.SMB.forget()
    return [name for name, done in kept.items() if not done]


def host_name(name: str, domain: str) -> None:
    if socket.gethostname() != name and not shell.succeeds("hostnamectl", "set-hostname", name):
        try:
            socket.sethostname(name)
        except OSError as e:
            events.event(f"settings: the name of this device could not be changed to {name}: {e.strerror}")
    full = f"{name}.{domain.lower()}\t{name}" if "." in domain else name
    line, old = f"127.0.1.1\t{full}", files.old(HOSTS)
    new = re.sub(r"^127\.0\.1\.1.*$", lambda _: line, old, flags=re.MULTILINE)
    if line not in new.split("\n"):
        new = f"{old}{'' if old.endswith('\n') or not old else '\n'}{line}\n"
    if new != old:
        files.write_mountable(HOSTS, new)


def put_to_use(check: Check) -> list[str]:
    """The secrets and the programs that failed: the settings are saved all the same."""
    failed = secrets(check)
    try:
        host_name(check.values["HOSTNAME"], check.values["DOMAIN"])
    except OSError as e:
        events.event(f"settings: {HOSTS} could not be written: {e.strerror}")
        failed.append("hosts")
    return failed + [module[0] for module in PROGRAMS if shell.code(paths.HOME / "run", *module)]
