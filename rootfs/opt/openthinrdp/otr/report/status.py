"""The status of the device: KEY=value lines for the manager, then the last errors and events. One function a value."""

import os
import re
import socket
import time
import unicodedata
from collections.abc import Callable, Iterator
from functools import cached_property
from pathlib import Path

from .. import conf, device, events, files, hardware, net, paths, shell, signed, vault
from ..kiosk import keyboard
from ..net import eap, wifi
from ..settings import central, pin

LIBRARIES = "common"
# what only the shell libraries know yet, in one call: a name, then what prints its value
FACTS = {
    "vm": "kread kiosk.vm 80 | head -1",
    "quality": "kread kiosk.quality 256 | head -1",
    "kbd_x": "kread kiosk.kbd 64 | head -1",
}
UNATTENDED = Path("/var/log/unattended-upgrades/unattended-upgrades.log")
DELL = Path("/sys/class/firmware-attributes/dell-wmi-sysman/attributes")
REBOOT_REQUIRED = Path("/run/reboot-required")
# the class of a USB device or of its first interface, by the kind of peripheral the manager shows
PERIPHERALS = {
    "07": "printer",
    "0e": "camera",
    "01": "audio",
    "08": "storage",
    "0b": "smartcard",
    "02": "serial",
    "0a": "serial",
    "03": "input",
    "e0": "wireless",
    "ff": "serial",
}


class Device:
    """What more than one value needs, read once."""

    def __init__(self) -> None:
        self.settings = conf.Layers()
        self.name = socket.gethostname()
        self.network = hardware.network()
        self.model = hardware.model()
        self.nic = self.network.main
        self.address = hardware.address(self.nic)
        self.gateway, routed = hardware.route()
        # no address on the main adapter: the one of the default route (the device is reachable there)
        if not self.address and (address := hardware.address(routed)):
            self.nic, self.address = routed, address

    @cached_property
    def facts(self) -> dict[str, str]:
        code = "\n".join(f"{{ {what}\n}}; printf '\\0'" for what in FACTS.values())
        return {name: value.rstrip("\n") for name, value in zip(FACTS, shell.fields(LIBRARIES, code))}

    @cached_property
    def credentials(self) -> Path:
        """The file with the account of the management folder."""
        return vault.Secret("smb.cred").path()

    @cached_property
    def folder_login(self) -> str:
        return files.read(self.credentials) or ""

    @cached_property
    def session_user(self) -> str | None:
        return device.session()

    @property
    def in_session(self) -> bool:
        return self.session_user is not None

    @cached_property
    def signin(self) -> str:
        """signin-key.sh status: the TPM, its lockout, who is enrolled here (never a secret)."""
        return shell.output(paths.HOME / "signin-key.sh", "status")


def session(d: Device) -> str:
    if not d.in_session:
        return "none"
    return f"active ({d.session_user})" if d.session_user else "active"


def session_server(d: Device) -> str | None:
    """The session host after the broker's redirect (address:port, written by the kiosk), by its name in the DNS. Read
    as data: an address only, a name only of the letters of a host name."""
    address = d.facts["vm"].rpartition(":")[0].removeprefix("[").removesuffix("]")
    if not d.in_session or not re.fullmatch(r"[0-9]{1,3}(\.[0-9]{1,3}){3}|[0-9a-fA-F:]{2,39}", address):
        return None
    words = shell.output("getent", "hosts", address, timeout=3).split()
    name = words[1] if len(words) > 1 else ""
    return name if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", name) else address


def quality(d: Device) -> str | None:
    """Latency and traffic of the session. The kiosk account writes the file: numbers only."""
    q = d.facts["quality"].split()[:7]
    if not d.in_session or len(q) < 7 or not all(re.fullmatch(r"0|[1-9][0-9]{0,14}", x) for x in q) or q[0] == "0":
        return None
    samples, total, _, received_before, received, _, seconds = map(int, q)
    tenths = total // samples
    return f"{tenths // 10}.{tenths % 10} ms {(received - received_before) * 8 // 1000 // max(seconds, 1)} kbit/s"


def transport(d: Device) -> str:
    in_use = "no session"
    if d.in_session:
        in_use = "udp" if "xfreerdp3" in shell.output("ss", "-uanp") else "tcp"
    # as a service there is no HOME, and without it xfreerdp3 prints nothing
    built = shell.output("xfreerdp3", "--buildconfig", env={"HOME": os.environ.get("HOME") or "/root"})
    udp = "" if "WITH_RDPEUDP=ON" in built else ", FreeRDP without UDP"
    return f"{d.settings.get('TRANSPORT')} (in use: {in_use}{udp})"


def monitors(_d: Device) -> str:
    return "".join(f"{s.name} {s.mode}  " for s in hardware.screens()) or "none"


def webcam(_d: Device) -> str:
    return hardware.usb_of(hardware.SYS / "class/video4linux/video0") or "none"


def usb(_d: Device) -> str:
    return "".join(f"{u.ident} {u.name}; " for u in hardware.usb())


def peripherals(_d: Device) -> str:
    """<kind> <vendor:product> <name>, for the device page of the manager and its notice when a required one is gone."""
    found = ""
    for u in hardware.usb():
        of = next(iter(u.interfaces), "") if u.device_class in ("00", "ef") else u.device_class
        kind = PERIPHERALS.get(of, "other")
        if of == "ff" and not any(u.path.glob("*:1.0/ttyUSB*")):
            kind = "other"
        found += f"{kind} {u.ident} {u.name.replace(';', '')}; "
    return found


def ac_recovery(d: Device) -> str | None:
    """What a Dell does when the power comes back (read without the BIOS password): Off = it stays off."""
    if d.model.vendor == "Dell Inc." and not DELL.is_dir():
        shell.succeeds("modprobe", "-q", "dell-wmi-sysman")
    return files.read(DELL / "AcPwrRcvry/current_value")


def temperature(_d: Device) -> str:
    zones = (hardware.read(z) for z in (hardware.SYS / "class/thermal").glob("thermal_zone*/temp"))
    return f"{max((int(t) for t in zones if t.isdigit()), default=0) // 1000} C"


def ram(_d: Device) -> str:
    kib = hardware.memory()
    return f"{(kib['MemTotal'] - kib['MemAvailable']) // 1024} / {kib['MemTotal'] // 1024} MB"


def cpu_load(_d: Device) -> str:
    """The load of the last 5 minutes over the cores (100% = every core busy)."""
    load, cores = hardware.read(hardware.PROC / "loadavg").split()[1], len(os.sched_getaffinity(0))
    return f"{int(float(load) * 100 / cores + 0.5)}% ({load} / {cores})"


def disk_free(_d: Device) -> str:
    rows = shell.output("df", "-h", "/").splitlines()[1:]
    return rows[0].split()[3] if rows else ""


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


def wifi_status(d: Device) -> str:
    """The network, signal and address of the Wi-Fi, never its key."""
    wifi = next(iter(d.network.wifi), "")
    enterprise = ""
    if (security := d.settings.get("WIFI_SECURITY")) in ("peap", "tls"):
        enterprise = (
            f" (802.1X {security.upper()}{''.join(f', {w}' for w in eap.warning(d.settings.get).splitlines())})"
        )
    if not wifi:
        return "no adapter"
    link = shell.output("iw", "dev", wifi, "link")
    if "Connected" in link:
        told = {key.strip(): value for key, _, value in (line.partition(": ") for line in link.splitlines())}
        address = shell.output("ip", "-4", "-o", "addr", "show", "dev", wifi).split()[3:4]
        return (
            f"connected to {told.get('SSID', '')}{enterprise}, signal {told.get('signal', '')}, IP {' '.join(address)}"
        )
    if d.settings.get("WIFI") != "on":
        return "off"
    missing = eap.missing(d.settings.get, security) if enterprise else ""
    incomplete = f": 802.1X settings incomplete, {missing}" if missing else ""
    return f"on but NOT connected ({d.settings.get('WIFI_SSID')}){enterprise}{incomplete}"


def wifi_networks(d: Device) -> str:
    """The networks it knows, by name: the main one, the others of the settings, its own."""
    lists = (
        ("main", [d.settings.get("WIFI_SSID")]),
        ("settings", [d.settings.get(f"WIFI_SSID_{n}") for n in (2, 3, 4)]),
        ("device", wifi.known_names()),
    )
    return "; ".join(f"{kind}: {', '.join(filter(None, names))}" for kind, names in lists if any(names))


def next_power_on(_d: Device) -> str:
    alarm = hardware.read(hardware.SYS / "class/rtc/rtc0/wakealarm")
    return time.strftime("%a %d/%m %H:%M", time.localtime(int(alarm))) if alarm.isdigit() else "none"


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
