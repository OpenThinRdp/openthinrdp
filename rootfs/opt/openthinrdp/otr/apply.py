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

from . import conf, device, events, files, hardware, jobs, paths, shell, stats, vault
from .kiosk import keyboard
from .net import apply as network_apply
from .settings import pin

ETC = Path("/etc")
ZONES = Path("/usr/share/zoneinfo")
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
            shell.succeeds("systemctl", "enable" if on else "disable", unit)
        if shell.succeeds("systemctl", "is-active", "-q", unit) != on:
            shell.succeeds("systemctl", "start" if on else "stop", "--no-block", unit)


def time_servers(run: Run) -> None:
    """Empty: the Debian pool."""
    servers = run.settings.get("NTP")
    text = f"[Time]\nNTP={servers}\nFallbackNTP=\n" if servers else ""
    if files.update(ETC / "systemd/timesyncd.conf.d/openthinrdp.conf", text) and run.now:
        shell.succeeds("systemctl", "restart", "systemd-timesyncd")


def report_interval(run: Run) -> None:
    """How often the status is sent: a drop-in of the report timer."""
    text = f"[Timer]\nOnUnitActiveSec=\nOnUnitActiveSec={run.settings.report_minutes()}min\n"
    if files.update(ETC / "systemd/system/openthinrdp-report.timer.d/interval.conf", text):
        shell.succeeds("systemctl", "daemon-reload")
        if run.now:
            shell.succeeds("systemctl", "restart", "openthinrdp-report.timer")


def time_zone(run: Run) -> None:
    """Empty: the one of the image. The clock, the logs, the power schedule and, through FreeRDP, the session."""
    zone, clock = run.settings.get("TIMEZONE"), ETC / "localtime"
    wanted = ZONES / zone
    if not zone or not wanted.is_file() or (clock.is_symlink() and clock.readlink() == wanted):
        return
    clock.unlink(missing_ok=True)
    clock.symlink_to(wanted)
    (ETC / "timezone").write_text(f"{zone}\n")
    events.event(f"time zone: {zone}")
    if run.now:  # the power-on alarm is in local time
        shell.succeeds(paths.HOME / "run", "schedule", "alarm")


def by_the_clock(run: Run) -> None:
    """Hours or jobs of the manager: looked at every minute (otr/schedule.py), on a device that has any."""
    hours = run.settings.get("POWER_ON_TIME") or run.settings.get("POWER_OFF_TIME")
    want(bool(hours) or jobs.FILE.exists(), "openthinrdp-schedule.timer")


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
        if not re.fullmatch("[0-9a-f]{4}:[0-9a-f]{4}", wanted):
            events.event(f"USB: {wanted} is not a vendor:product id, left out of the rules")
            continue
        vendor, _, product = wanted.partition(":")
        lines.append(f'SUBSYSTEM=="usb", ATTRS{{idVendor}}=="{vendor}", ATTRS{{idProduct}}=="{product}", {ignore}')
    lines.append(f'SUBSYSTEM=="usb", ENV{{DEVTYPE}}=="usb_interface", ATTR{{bInterfaceClass}}=="0b", {keep}')
    # pcscd looks at the device, not at the interface: cleared there too when it has a 0b interface
    lines.append(f'SUBSYSTEM=="usb", ENV{{DEVTYPE}}=="usb_device", ENV{{ID_USB_INTERFACES}}=="*:0b*", {keep}')
    return "".join(f"{line}\n" for line in lines)


def unmount_passed() -> None:
    """Storage mounted (by usb-mount.sh, in /media) from a device that Windows gets now. Disks on USB only: an internal
    SATA disk is sd* too. The rule of what stays here is the one usb-mount.sh asks (lib/usb.sh)."""
    stays = 'd=$(usb_of_block "$1") || exit 0; usb_mount_here "$d" && ! usb_redirected "$(usb_dev_id "/dev/$1")"'
    for line in (files.read(hardware.PROC / "mounts") or "").splitlines():
        source, where = line.split()[:2]
        if source.startswith("/dev/sd") and where.startswith("/media/"):
            if shell.call("common usb", stays, source.removeprefix("/dev/")).returncode:
                shell.succeeds("systemd-mount", "--umount", where)


def usb(run: Run) -> None:
    if not files.update(ETC / "udev/rules.d/71-openthinrdp-usb-whole.rules", usb_rules(run.settings)):
        return
    shell.succeeds("udevadm", "control", "--reload")
    shell.succeeds("udevadm", "trigger", "--subsystem-match=usb", "--action=change")
    shell.succeeds("systemctl", "try-restart", "pcscd.service")
    unmount_passed()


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
        shell.succeeds("systemctl", "try-reload-or-restart", "ssh")


def kiosk_account(_run: Run) -> None:
    """Locked, never an empty password (anybody could log in on a console)."""
    if shell.output("passwd", "-S", paths.KIOSK_USER).split()[1:2] == ["NP"]:
        shell.succeeds("passwd", "-l", paths.KIOSK_USER)


def certificates(_run: Run) -> None:
    """The authorities of the site in the system trust store too."""
    shell.call("common", "ca_trust")


def keyboard_layout(run: Run) -> None:
    """Of the console and of X, which takes it at the next start of the session."""
    layout, file = keyboard.wanted(run.settings), ETC / "default/keyboard"
    if f'XKBLAYOUT="{layout}"' in (files.read(file) or "").splitlines():
        return
    files.update(file, f'XKBMODEL="pc105"\nXKBLAYOUT="{layout}"\nXKBVARIANT=""\nXKBOPTIONS=""\n')
    shell.succeeds("setupcon", "-k", "--force")


def network(run: Run) -> None:
    """Then the VPN, in a unit of its own: the server's name may need a network still coming, and a child of this
    program would end with the service that ran it."""
    network_apply.apply(run.settings)
    shell.succeeds(
        "systemd-run",
        "--collect",
        "--no-block",
        "--quiet",
        f"--unit=openthinrdp-vpn-apply-{os.getpid()}",
        paths.HOME / "vpn.sh",
        "apply",
    )


STEPS: tuple[Callable[[Run], None], ...] = (
    time_servers,
    report_interval,
    time_zone,
    by_the_clock,
    anonymous_data,
    security_updates,
    usb,
    ssh,
    kiosk_account,
    certificates,
    keyboard_layout,
    network,
)


def main(arguments: list[str]) -> int:
    wait = float(os.environ.get("OTR_LOCK_WAIT", LOCK_WAIT))
    with files.locked(device.APPLYING, wait) as mine:
        if not mine:
            events.event("apply: the lock of another apply was not released in time, gave up")
            return 1
        pin.migrate()  # a PIN hash that came in a settings file (site stick, package) goes to its file of root
        run = Run(conf.Layers(), now=arguments == ["now"])
        for step in STEPS:
            try:
                step(run)
            except Exception as why:  # one step that fails stops no other, the network above all
                events.event(f"apply: {step.__name__} failed: {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
