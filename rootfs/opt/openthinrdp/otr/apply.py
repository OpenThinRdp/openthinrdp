"""run apply boot | now: the settings put on the system, as root: time, updates, USB, SSH, keyboard, then the network.

boot: at startup. now: after a change, the services whose settings changed are started again. Each step writes only what
changed (the device switches itself off after a session, and a restart or a reload of systemd at every start would
make the screen wait). One at a time: the boot, the settings screen and the central configuration all start it.
"""

import os
import re
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import authorities, conf, device, events, files, jobs, paths, proxy, shell, stats, steps, vault
from .kiosk import keyboard
from .net import apply as network_apply
from .settings import pin, values
from .usb import mount

ETC = Path("/etc")
LOCK_WAIT = 300
PQ_ONLY = "KexAlgorithms mlkem768x25519-sha256,sntrup761x25519-sha512,sntrup761x25519-sha512@openssh.com\n"


@dataclass(frozen=True)
class Run:
    settings: conf.Layers
    now: bool  # after a change: what changed is started again


def want(on: bool, *units: str) -> None:
    """Each unit enabled and running, or disabled and stopped, touching only what is not so yet: enable and disable
    reload systemd even with nothing to change, and systemd starts nothing while it reloads."""
    for unit in units:
        enabled = shell.output("systemctl", "is-enabled", unit).strip() == "enabled"
        if enabled != on:
            shell.done("systemctl", "enable" if on else "disable", unit)
        if shell.active(unit) != on:
            shell.done("systemctl", "start" if on else "stop", "--no-block", unit)


def time_servers(run: Run) -> None:
    """Empty: the Debian pool."""
    servers = run.settings.get("NTP")
    text = f"[Time]\nNTP={servers}\nFallbackNTP=\n" if servers else ""
    if files.update(ETC / "systemd/timesyncd.conf.d/openthinrdp.conf", text) and run.now:
        shell.done("systemctl", "restart", "systemd-timesyncd")


def report_interval(run: Run) -> None:
    """How often the status is sent: a drop-in of the report timer."""
    text = f"[Timer]\nOnUnitActiveSec=\nOnUnitActiveSec={run.settings.report_minutes()}min\n"
    if files.update(ETC / "systemd/system/openthinrdp-report.timer.d/interval.conf", text):
        shell.done("systemctl", "daemon-reload")
        if run.now:
            shell.done("systemctl", "restart", "openthinrdp-report.timer")


def time_zone(run: Run) -> None:
    """Empty: the one of the image. The clock, the logs, the power schedule and, through FreeRDP, the session."""
    zone, clock = run.settings.get("TIMEZONE"), ETC / "localtime"
    wanted = paths.ZONES / zone
    if not zone or not wanted.is_file() or (clock.is_symlink() and clock.readlink() == wanted):
        return
    # before the link, which says the zone is in place: cut in between, both are written again
    files.write(ETC / "timezone", f"{zone}\n")
    new = clock.with_name(f".{clock.name}.new")
    new.unlink(missing_ok=True)
    new.symlink_to(wanted)
    new.replace(clock)
    events.event(f"time zone: {zone}")
    if run.now:  # the power-on alarm is in local time
        shell.done(paths.HOME / "run", "schedule", "alarm")


def by_the_clock(run: Run) -> None:
    """Hours or jobs of the manager: looked at every minute (otr/schedule.py), on a device that has any."""
    hours = run.settings.get("POWER_ON_TIME") or run.settings.get("POWER_OFF_TIME")
    want(bool(hours) or jobs.FILE.exists(), "openthinrdp-schedule.timer")


def _apt_proxy(site: proxy.Proxy | None) -> None:
    asked = ETC / "apt/apt.conf.d/55openthinrdp-proxy"
    if not site:
        asked.unlink(missing_ok=True)
        return
    script = paths.HOME / "proxy-of.sh"
    wanted = "".join(f'Acquire::{way}::Proxy-Auto-Detect "{script}";\n' for way in ("http", "https"))
    # the relay serves one request to a connection
    files.update(asked, wanted + ('Acquire::http::Pipeline-Depth "0";\n' if site.user else ""))


def proxy_of_the_site(run: Run) -> None:
    """PROXY for apt, the daily security updates too, and for Tailscale; the programs of this package read it
    themselves (otr/proxy.py). With a user, the relay that signs in runs."""
    site = proxy.read(run.settings.get("PROXY"))
    _apt_proxy(site)
    service = ETC / "systemd/system/tailscaled.service.d/openthinrdp-proxy.conf"
    if site:
        given = {"HTTP_PROXY": site.url, "HTTPS_PROXY": site.url, "NO_PROXY": ",".join(proxy.bypass(run.settings))}
        # "%" is read by systemd in a unit
        lines = "".join(f'Environment="{name}={value.replace("%", "%%")}"\n' for name, value in given.items())
        changed = files.update(service, f"[Service]\n{lines}")
    else:
        changed = service.is_file()
        service.unlink(missing_ok=True)
    want(bool(site and site.user), "openthinrdp-proxy.service")
    if changed:
        shell.done("systemctl", "daemon-reload")
        shell.done("systemctl", "try-restart", "tailscaled.service")


def anonymous_data(run: Run) -> None:
    """Switched off: the id goes now, not at the next report."""
    if stats.level(run.settings) == "off":
        stats.forget()


def security_updates(run: Run) -> None:
    """Of Debian (FreeRDP aside: apt.conf.d/52openthinrdp-security), SECURITY_UPDATES=on|off."""
    if not shutil.which("unattended-upgrade"):
        return
    on = run.settings.get("SECURITY_UPDATES") != "off"
    text = f'APT::Periodic::Update-Package-Lists "{int(on)}";\nAPT::Periodic::Unattended-Upgrade "{int(on)}";\n'
    files.update(ETC / "apt/apt.conf.d/20auto-upgrades", text)
    # the timers always follow the key, not only a changed file: the package already writes "1"
    want(on, "apt-daily.timer", "apt-daily-upgrade.timer")


def usb_rules(settings: conf.Layers) -> str:
    """What goes whole to Windows pcscd must not open; smart card readers (class 0b) instead always belong to pcscd and
    go through /smartcard: inside a remote session Windows shows programs only the readers redirected that way."""
    ignore, keep = 'ENV{PCSCLITE_IGNORE}="1"', 'ENV{PCSCLITE_IGNORE}=""'
    lines = ["# written by OpenThinRDP (otr/apply.py) from USB_MODE and USB_REDIRECT: do not edit"]
    if settings.get("USB_MODE") != "disks":
        lines.append(f'SUBSYSTEM=="usb", {ignore}')
    for wanted in settings.get("USB_REDIRECT").split():
        # the rules are read by root: a quote in a value would add keys to them
        if not re.fullmatch(values.USB_ID, wanted):
            events.event(f"USB: {wanted} is not a vendor:product id, left out of the rules")
            continue
        vendor, _, product = wanted.partition(":")
        lines.append(f'SUBSYSTEM=="usb", ATTRS{{idVendor}}=="{vendor}", ATTRS{{idProduct}}=="{product}", {ignore}')
    lines.append(f'SUBSYSTEM=="usb", ENV{{DEVTYPE}}=="usb_interface", ATTR{{bInterfaceClass}}=="0b", {keep}')
    # pcscd looks at the device, not at the interface: cleared there too when it has a 0b interface
    lines.append(f'SUBSYSTEM=="usb", ENV{{DEVTYPE}}=="usb_device", ENV{{ID_USB_INTERFACES}}=="*:0b*", {keep}')
    return "".join(f"{line}\n" for line in lines)


def usb(run: Run) -> None:
    if not files.update(ETC / "udev/rules.d/71-openthinrdp-usb-whole.rules", usb_rules(run.settings)):
        return
    shell.done("udevadm", "control", "--reload")
    shell.done("udevadm", "trigger", "--subsystem-match=usb", "--action=change")
    if paths.PCSCD.exists():  # without PC/SC there is no such unit: systemctl would fail at every new rule
        shell.done("systemctl", "try-restart", "pcscd.service")
    mount.unmount_passed(run.settings)


def ssh(run: Run) -> None:
    """Key login only, the keys of /etc/openthinrdp/authorized_keys (management folder or image), no root."""
    keys = paths.ETC / "authorized_keys"
    on = run.settings.get("SSH") == "on" and keys.is_file() and keys.stat().st_size > 0
    text = (
        "PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin no\n"
        f"AuthorizedKeysFile {keys}\nAllowUsers otradmin\n"
    )
    # SSH_PQ_ONLY: no classic key exchange at all. Off, OpenSSH 10 still takes ML-KEM with every client that has it
    if run.settings.get("SSH_PQ_ONLY") == "on":
        text += PQ_ONLY
    changed = files.update(ETC / "ssh/sshd_config.d/openthinrdp.conf", text)
    changed = vault.host_keys(create=on) or changed  # made at the first use of SSH
    want(on, "ssh")
    if on and changed:
        shell.done("systemctl", "try-reload-or-restart", "ssh")


def kiosk_account(_run: Run) -> None:
    """Locked, never an empty password (anybody could log in on a console)."""
    if not (said := shell.output("passwd", "-S", paths.KIOSK_USER).split()):
        events.event(f"apply: whether the {paths.KIOSK_USER} account is locked could not be seen")
    elif said[1:2] == ["NP"]:
        shell.done("passwd", "-l", paths.KIOSK_USER)


def kept_logs(run: Run) -> None:
    """The folder of the logs of FreeRDP kept (session/log_archive.py), for the kiosk account, once they are wanted."""
    folder = paths.LOG / paths.FREERDP_LOGS
    if run.settings.get("RDP_LOG_ARCHIVE") == "on" and not folder.is_dir():
        owner = ("-o", paths.KIOSK_USER, "-g", paths.KIOSK_USER)
        shell.done("install", "-d", "-m", "0750", *owner, str(folder))


def certificates(_run: Run) -> None:
    authorities.install()


def keyboard_layout(run: Run) -> None:
    """Of the console and of X, which takes it at the next start of the session."""
    layout, file = keyboard.wanted(run.settings), ETC / "default/keyboard"
    if f'XKBLAYOUT="{layout}"' in files.lines(files.read(file)):
        return
    files.update(file, f'XKBMODEL="pc105"\nXKBLAYOUT="{layout}"\nXKBVARIANT=""\nXKBOPTIONS=""\n')
    shell.done("setupcon", "-k", "--force")


def network(run: Run) -> None:
    """Then the VPN, in a unit of its own: the server's name may need a network still coming, and a child of this
    program would end with the service that ran it."""
    network_apply.apply(run.settings)
    want(network_apply.switched() and run.settings.get("NETMODE") == "static", network_apply.CABLE)
    if not shell.apart(f"openthinrdp-vpn-apply-{os.getpid()}", paths.HOME / "run", "net.vpn", "apply"):
        events.event("apply: the VPN could not be started")


STEPS: tuple[Callable[[Run], None], ...] = (
    time_servers,
    report_interval,
    time_zone,
    by_the_clock,
    anonymous_data,
    proxy_of_the_site,
    security_updates,
    usb,
    ssh,
    kiosk_account,
    kept_logs,
    certificates,
    keyboard_layout,
    network,
)


def main(arguments: list[str]) -> int:
    if arguments not in ([], ["boot"], ["now"]):  # none is boot
        print("usage: run apply boot | now", file=sys.stderr)
        return 2
    with files.locked(device.APPLY_LOCK, LOCK_WAIT) as mine:
        if not mine:
            events.event("apply: the lock of another apply was not released in time, gave up")
            return 1
        with files.shown(device.APPLYING):
            pin.migrate()  # a PIN hash that came in a settings file (site stick, package) goes to its file of root
            if (settings := conf.for_a_program()) is None:
                return 1
            steps.each("apply", STEPS, Run(settings, now=arguments == ["now"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
