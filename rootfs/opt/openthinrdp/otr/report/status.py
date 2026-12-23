"""The status of the device: KEY=value lines for the manager, then the last errors and events. One function a value."""

import re
import time
import unicodedata
from collections.abc import Callable, Iterator
from pathlib import Path

from .. import conf, events, files, net, paths, shell, signed, vault
from ..kiosk import keyboard
from ..settings import central, pin
from .about import Device
from .machine import (
    ac_recovery,
    cpu_load,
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

UNATTENDED = Path("/var/log/unattended-upgrades/unattended-upgrades.log")
REBOOT_REQUIRED = Path("/run/reboot-required")


def failed_units(_d: Device) -> str:
    listed = shell.output("systemctl", "--failed", "--no-legend", "--plain")
    return "".join(f"{line.split()[0]} " for line in listed.splitlines() if line.strip()) or "none"


def journal_errors(*options: str) -> list[str]:
    return shell.output("journalctl", "-b", "-p", "err", "--no-pager", "-q", *options).splitlines()


def unattended(log: str) -> tuple[str, str]:
    """The last real run of unattended-upgrades and the last one that installed something (dry runs do not count)."""
    check, installed = "never", "never"
    for run in re.split(r"(?=^.*Starting unattended upgrades script)", log, flags=re.MULTILINE):
        if "Starting unattended upgrades script" not in run or "dry-run" in run:
            continue
        day, clock = run.split()[:2]
        check = f"{day} {clock[:8]}"
        if packages := re.findall(r"^.*Packages that will be upgraded:.*$", run, re.MULTILINE):
            if count := len(packages[-1].split()) - 8:
                installed = f"{check} ({count} packages)"
    return check, installed


def program(name: str, *args: str) -> Callable[[Device], str]:
    """What a program of ours says, without the newline at its end."""
    return lambda _d: shell.output(paths.HOME / name, *args).rstrip("\n")


def state_file(name: str, missing: str = "") -> Callable[[Device], str]:
    return lambda _d: (files.read(paths.STATE / name) or missing).rstrip("\n")


def setting(key: str) -> Callable[[Device], str]:
    return lambda d: d.settings.get(key)


def fact(name: str, missing: str = "") -> Callable[[Device], str]:
    return lambda d: d.facts[name] or missing


def account(d: Device) -> str:
    """The account of the management folder, never the password."""
    login = conf.parse(d.folder_login)
    user, domain = login.get("username", ""), login.get("domain", "")
    if domain and not re.search(r"[\\@]", user):
        return f"{domain}\\{user or 'none'}"
    return user or "none"


def pending(_d: Device) -> str:
    """The settings changed here with the PIN: their names only, any device of the folder could write this file in its
    name."""
    return " ".join(re.findall(r"^([A-Z][A-Z0-9_]*)=", files.read(central.PENDING) or "", re.MULTILINE))


def report_interval(d: Device) -> int:
    value = d.settings.get("REPORT_INTERVAL")
    return int(value) if re.fullmatch(r"[0-9]{1,6}", value) else 5


def jobs(_d: Device) -> str:
    return (files.read(paths.STATE / "jobs-last") or "").replace("\n", " ")


def branding(_d: Device) -> str:
    return (files.read(paths.STATE / "branding/source") or "").replace("\n", " ").removesuffix(
        " "
    ) or "logo=image splash=image"


def signin(key: str) -> Callable[[Device], str]:
    return lambda d: "".join(line.partition("=")[2] for line in d.signin.splitlines() if line.startswith(f"{key}="))


def signin_people(d: Device) -> str:
    people = (line.partition("=")[2].split() for line in d.signin.splitlines() if line.startswith("person="))
    return " ".join(":".join(person[:3]) for person in people)


# the status file, in its order; None = no line
VALUES: tuple[tuple[str, Callable[[Device], object]], ...] = (
    ("UPDATED", lambda _d: time.strftime("%Y-%m-%d %H:%M:%S")),
    # the same moment in UTC: the manager may be in another time zone than the device
    ("UPDATED_UTC", lambda _d: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())),
    ("HOSTNAME", lambda d: d.name),
    ("IP", lambda d: d.address or "none"),
    ("MAC", lambda d: d.network.attribute(d.nic, "address")),
    ("NIC", lambda d: d.nic),
    ("NETWORK", setting("NETMODE")),
    ("GATEWAY", lambda d: d.gateway),
    ("DNS", lambda _d: "".join(f"{s} " for s in net.nameservers())),
    # networkd since 0.5.0, or why the device is still on the old network (otr/net/migrate.py)
    ("NETWORKD", lambda _d: (files.read(net.RECORD) or "").strip()),
    ("DEFAULT_USER", setting("DEFAULT_USER")),
    ("SESSION", session),
    ("SESSION_SERVER", session_server),
    ("TRANSPORT", transport),
    ("TIME_SYNC", lambda _d: shell.output("timedatectl", "show", "-p", "NTPSynchronized", "--value").rstrip("\n")),
    ("UPTIME", lambda _d: shell.output("uptime", "-p").rstrip("\n").removeprefix("up ")),
    ("BOOT_TIME", lambda _d: shell.output("systemd-analyze").partition("\n")[0].rpartition("= ")[2]),
    ("MONITORS", monitors),
    ("WEBCAM", webcam),
    ("USB", usb),
    ("PERIPHERALS", peripherals),
    ("HW_MODEL", lambda d: f"{d.model.vendor} {d.model.product}"),
    ("HW_SERIAL", lambda d: d.model.serial),
    ("BIOS", lambda d: f"{d.model.bios_version} {d.model.bios_date}"),
    ("FW_AC_RECOVERY", ac_recovery),
    ("SESSION_QUALITY", quality),
    ("KEYBOARD", lambda d: keyboard.wanted(d.settings)),
    ("KEYBOARD_X", lambda d: k if re.fullmatch(r"[a-z][a-z0-9_,-]{0,40}", k := d.facts["kbd_x"]) else None),
    ("JOBS", jobs),
    ("TEMPERATURE", temperature),
    ("DISK_FREE", disk_free),
    ("RAM", ram),
    ("CPU_LOAD", cpu_load),
    ("FAILED_UNITS", failed_units),
    ("SYSTEM_ERRORS", lambda _d: len(journal_errors())),
    ("FREERDP", lambda _d: shell.output("dpkg-query", "-W", "-f", "${Version}", "libfreerdp-client3-3")),
    ("SOFTWARE", lambda _d: (files.read(paths.HOME / "VERSION") or "").rstrip("\n")),
    ("UPDATE_VERSION", state_file("update-version", "none")),
    ("CENTRAL_CONFIG", state_file("central-status", "never read")),
    ("LOCAL_PENDING", pending),
    ("UPDATE_FROM", setting("UPDATE_FROM")),
    ("UPDATE_KEY", setting("UPDATE_KEY")),
    ("UPDATE_TO", setting("UPDATE_TO")),
    ("SITE_KEY", lambda _d: signed.site().fingerprints[0] or "none"),
    ("SITE_KEY_PQ", lambda _d: signed.site().fingerprints[1] or "none"),
    ("PROJECT_KEY_PQ", lambda _d: signed.project().fingerprints[1] or "none"),
    ("PQ_REQUIRED", lambda _d: " ".join(signed.required())),
    ("VPN", program("vpn.sh", "status")),
    ("VPN_PUBLIC_KEY", lambda d: program("vpn.sh", "pubkey")(d) if d.settings.get("VPN") == "wireguard" else None),
    ("DOT1X", program("dot1x.sh", "status")),
    ("MGMT_ACCOUNT", account),
    ("GROUP", state_file("central-group-name")),
    ("BRANDING", branding),
    ("SHARE_UPDATE", state_file("update/status", "never checked")),
    ("SECURITY_UPDATES", setting("SECURITY_UPDATES")),
    ("ANON_STATS", setting("ANON_STATS")),
    ("REPORT_INTERVAL", report_interval),
    ("SECRETS", lambda _d: vault.mode()),
    ("LAST_UPDATE_CHECK", lambda _d: unattended(files.read(UNATTENDED) or "")[0]),
    ("LAST_UPDATE", lambda _d: unattended(files.read(UNATTENDED) or "")[1]),
    ("REBOOT_REQUIRED", lambda _d: "yes" if REBOOT_REQUIRED.is_file() else "no"),
    ("WIFI_STATUS", wifi_status),
    ("WIFI_NETWORKS", wifi_networks),
    ("NEXT_POWER_ON", next_power_on),
    *((f"SIGNIN_{key.upper()}", signin(key)) for key in ("tpm", "lockout", "fp", "fails", "blocked")),
    ("SIGNIN_PEOPLE", signin_people),
)


def line(key: str, value: object) -> str:
    """A name from outside (USB, DMI, a network) with a line break in it adds no line of its own."""
    return f"{key}={''.join(c for c in str(value) if unicodedata.category(c) != 'Cc')}"


def values(d: Device) -> Iterator[str]:
    for key, read in VALUES:
        try:
            value = read(d)
        except (OSError, ValueError, KeyError, IndexError) as e:  # one value missing, never a report not sent
            events.event(f"report: {key} not read ({e})")
            value = ""
        if value is not None:
            yield line(key, value)
    for key in (k for k in d.settings.keys if k != "HOSTNAME"):
        # never the Wi-Fi key; the PIN only as (set): the folder is readable by many and a short PIN is soon reversed
        value = ("(set)" if pin.is_set(d.settings) else "") if key == "SETTINGS_PIN_SHA256" else d.settings.get(key)
        yield line(f"CFG_{key}", value)


def collect(d: Device) -> str:
    errors = journal_errors("-o", "short")[-5:]
    recent = (files.read(paths.EVENTS) or "").splitlines()[-15:]
    lines = [*values(d), "", "--- last system errors (current boot)", *errors, "", "--- last events", *recent]
    return "".join(f"{text}\n" for text in lines)
