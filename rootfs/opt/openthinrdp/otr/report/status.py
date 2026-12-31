"""The status of the device: KEY=value lines for the manager, then the last errors and events. One function a value."""

import hashlib
import re
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from .. import conf, device, events, files, licensing, net, paths, proxy, sealed, secret, shell, signed
from ..kiosk import keyboard
from ..settings import central, pin
from .about import Facts
from .machine import (
    ac_recovery,
    cpu_load,
    deep_sleep,
    disk_free,
    monitors,
    next_power_on,
    peripherals,
    ram,
    temperature,
    usb,
    webcam,
)
from .network import wifi_networks, wifi_status
from .session import quality, session, session_server, transport

__all__ = ["Facts"]  # the report asks for it here

INTERNET_AGAIN = 3600  # seconds

REBOOT_REQUIRED = Path("/run/reboot-required")


def failed_units(_facts: Facts) -> str:
    asked = shell.run("systemctl", "--failed", "--no-legend", "--plain")
    if asked.returncode:
        raise OSError("systemctl did not answer")
    listed = asked.stdout
    return "".join(f"{line.split()[0]} " for line in files.lines(listed) if line.strip()) or "none"


def said_by(module: str, *args: str) -> Callable[[Facts], str]:
    """What a program of ours says, without the newline at its end."""
    return lambda _facts: shell.output(paths.HOME / "run", module, *args).rstrip("\n")


def internet(facts: Facts) -> str | None:
    """Whether the device reaches the Internet, the way its programs go (yes, no or what the proxy does), for the
    manager: only on a device that needs it (the licence of the sign-in, updates from GitHub, a proxy), looked at once
    an hour and again when the proxy or its password changes."""
    settings = facts.settings
    host = "openthinrdp.com" if settings.get("SIGNIN") in licensing.WAYS else ""
    if not host and (settings.get("PROXY") or settings.get("UPDATE_FROM") not in ("share", "off")):
        host = "github.com"
    if not host:
        return None
    seen = paths.STATE / "internet"
    site = proxy.read(settings.get("PROXY"))
    password = secret.PROXY_PASSWORD.read() or "" if site and site.user else ""
    asked = f"{host} {settings.get('PROXY')} {settings.get('PROXY_EXCEPT')} {password}"  # hashed: it has a password
    about = hashlib.sha256(files.to_bytes(asked)).hexdigest()
    before = files.old(seen).split()
    if before[:1] == [about] and files.younger(seen, INTERNET_AGAIN):
        return before[-1]
    found = proxy.reach(settings, host, seconds=5)
    files.write(seen, f"{about} {found}\n")
    return found


def state_file(name: str, missing: str = "") -> Callable[[Facts], str]:
    return lambda _facts: (files.read(paths.STATE / name) or missing).rstrip("\n")


def setting(key: str) -> Callable[[Facts], str]:
    return lambda facts: facts.settings.get(key)


def account(facts: Facts) -> str:
    """The account of the management folder, never the password."""
    login = conf.parse(facts.folder_login)
    user, domain = login.get("username", ""), login.get("domain", "")
    if domain and not re.search(r"[\\@]", user):
        return f"{domain}\\{user or 'none'}"
    return user or "none"


def keyboard_of_x(facts: Facts) -> str | None:
    layout = facts.kiosk(paths.KEYBOARD, 64)
    return layout if re.fullmatch(r"[a-z][a-z0-9_,-]{0,40}", layout) else None


def pending(_facts: Facts) -> str:
    """The settings changed here with the PIN: their names only, any device of the folder could write this file in its
    name."""
    return " ".join(re.findall(r"^([A-Z][A-Z0-9_]*)=", files.read(central.PENDING) or "", re.MULTILINE))


def job_results(_facts: Facts) -> str:
    return (files.read(paths.STATE / "jobs-last") or "").replace("\n", " ")


def script_run(event: str) -> Callable[[Facts], str | None]:
    """The last run of a script at EVENT: name|code|time."""
    return lambda _facts: conf.parse(files.read(paths.STATE / "scripts-last")).get(event)


def branding(_facts: Facts) -> str:
    return (files.read(paths.STATE / "branding/source") or "").replace("\n", " ").removesuffix(
        " "
    ) or "logo=image splash=image"


def signin_field(key: str) -> Callable[[Facts], str]:
    def of(facts: Facts) -> str:
        return "".join(line.partition("=")[2] for line in files.lines(facts.signin) if line.startswith(f"{key}="))

    return of


def signin_people(facts: Facts) -> str:
    people = (line.partition("=")[2].split() for line in files.lines(facts.signin) if line.startswith("person="))
    return " ".join(":".join(person[:3]) for person in people)


def vpn_public_key(facts: Facts) -> str | None:
    return said_by("net.vpn", "pubkey")(facts) if facts.settings.get("VPN") == "wireguard" else None


# the status file, in its order; None = no line
VALUES: tuple[tuple[str, Callable[[Facts], object]], ...] = (
    ("UPDATED", lambda _facts: time.strftime(events.TIME)),
    # the same moment in UTC: the manager may be in another time zone than the device
    ("UPDATED_UTC", lambda _facts: time.strftime(events.UTC, time.gmtime())),
    ("HOSTNAME", lambda facts: facts.name),
    ("IP", lambda facts: facts.address or "none"),
    ("MAC", lambda facts: facts.network.attribute(facts.nic, "address")),
    ("NIC", lambda facts: facts.nic),
    ("NETWORK", setting("NETMODE")),
    ("GATEWAY", lambda facts: facts.gateway),
    ("DNS", lambda _facts: "".join(f"{s} " for s in net.nameservers())),
    # networkd since 0.5.0, or why the device is still on the old network (otr/net/migrate.py)
    ("NETWORKD", lambda _facts: files.value(net.RECORD)),
    ("DEFAULT_USER", setting("DEFAULT_USER")),
    ("SESSION", session),
    ("SESSION_SERVER", session_server),
    ("TRANSPORT", transport),
    ("TIME_SYNC", lambda _facts: shell.output("timedatectl", "show", "-p", "NTPSynchronized", "--value").rstrip("\n")),
    ("UPTIME", lambda _facts: shell.output("uptime", "-p").rstrip("\n").removeprefix("up ")),
    ("BOOT_TIME", lambda _facts: shell.output("systemd-analyze").partition("\n")[0].rpartition("= ")[2]),
    ("MONITORS", monitors),
    ("WEBCAM", webcam),
    ("USB", usb),
    ("PERIPHERALS", peripherals),
    ("HW_MODEL", lambda facts: f"{facts.model.vendor} {facts.model.product}"),
    ("HW_SERIAL", lambda facts: facts.model.serial),
    ("BIOS", lambda facts: f"{facts.model.bios_version} {facts.model.bios_date}"),
    ("FW_AC_RECOVERY", ac_recovery),
    ("FW_DEEP_SLEEP", deep_sleep),
    ("SESSION_QUALITY", quality),
    ("KEYBOARD", lambda facts: keyboard.wanted(facts.settings)),
    ("KEYBOARD_X", keyboard_of_x),
    ("JOBS", job_results),
    *((f"SCRIPT_{event.upper()}", script_run(event)) for event in ("start", "session", "end", "job")),
    ("TEMPERATURE", temperature),
    ("DISK_FREE", disk_free),
    ("RAM", ram),
    ("CPU_LOAD", cpu_load),
    ("FAILED_UNITS", failed_units),
    ("SYSTEM_ERRORS", lambda facts: len(facts.journal_errors)),
    ("FREERDP", lambda _facts: device.freerdp()),
    ("SOFTWARE", lambda _facts: device.version()),
    ("UPDATE_VERSION", state_file("update-version", "none")),
    ("CENTRAL_CONFIG", state_file("central-status", "never read")),
    ("LOCAL_PENDING", pending),
    ("UPDATE_FROM", setting("UPDATE_FROM")),
    ("UPDATE_KEY", setting("UPDATE_KEY")),
    ("UPDATE_TO", setting("UPDATE_TO")),
    ("SITE_KEY", lambda _facts: signed.site().fingerprints[0] or "none"),
    ("SITE_KEY_PQ", lambda _facts: signed.site().fingerprints[1] or "none"),
    ("PROJECT_KEY_PQ", lambda _facts: signed.project().fingerprints[1] or "none"),
    ("PQ_REQUIRED", lambda _facts: " ".join(signed.required())),
    ("VPN", said_by("net.vpn", "status")),
    ("VPN_PUBLIC_KEY", vpn_public_key),
    ("DOT1X", said_by("net.dot1x", "status")),
    ("MGMT_ACCOUNT", account),
    ("GROUP", state_file("central-group-name")),
    ("BRANDING", branding),
    ("SHARE_UPDATE", state_file("update/status", "never checked")),
    ("SECURITY_UPDATES", setting("SECURITY_UPDATES")),
    ("ANON_STATS", setting("ANON_STATS")),
    ("REPORT_INTERVAL", lambda facts: facts.settings.report_minutes()),
    ("INTERNET", internet),
    ("SECRETS", lambda _facts: secret.mode()),
    # the manager encrypts the secrets of the folder for the devices that say it (sealed.py)
    ("SECRETS_KEY", lambda facts: sealed.public_key() if facts.settings.get("MGMT_SHARE") else None),
    ("LAST_UPDATE_CHECK", lambda facts: facts.unattended[0]),
    ("LAST_UPDATE", lambda facts: facts.unattended[1]),
    ("REBOOT_REQUIRED", lambda _facts: "yes" if REBOOT_REQUIRED.is_file() else "no"),
    ("WIFI_STATUS", wifi_status),
    ("WIFI_NETWORKS", wifi_networks),
    ("NEXT_POWER_ON", next_power_on),
    *((f"SIGNIN_{key.upper()}", signin_field(key)) for key in ("tpm", "lockout", "fp", "fails", "blocked")),
    ("SIGNIN_PEOPLE", signin_people),
)


def line(key: str, value: object) -> str:
    """A name from outside (USB, DMI, a network) with a line break in it adds no line of its own."""
    return f"{key}={files.printable(str(value))}"


def values(facts: Facts) -> Iterator[str]:
    unread = []
    for key, read in VALUES:
        try:
            value = read(facts)
        except (OSError, ValueError, KeyError, IndexError) as e:  # one value missing, never a report not sent
            unread.append(f"{key} ({e})")
            value = ""
        if value is not None:
            yield line(key, value)
    # once until they change: every new event starts a report
    said = f"report: not read: {', '.join(unread)}" if unread else ""
    events.once(paths.STATE / "unread-values", said)
    for key in (k for k in facts.settings.keys if k != "HOSTNAME"):
        # never the Wi-Fi key; the PIN only as (set): the folder is readable by many and a short PIN is soon reversed
        value = ("(set)" if pin.is_set(facts.settings) else "") if key == pin.KEY else facts.settings.get(key)
        yield line(f"CFG_{key}", value)


def collect(facts: Facts) -> str:
    try:
        errors = facts.journal_errors[-5:]
    except OSError as why:
        errors = [f"(not read: {why})"]
    recent = events.read()[-15:]
    lines = [*values(facts), "", "--- last system errors (current boot)", *errors, "", "--- last events", *recent]
    return "".join(f"{text}\n" for text in lines)
