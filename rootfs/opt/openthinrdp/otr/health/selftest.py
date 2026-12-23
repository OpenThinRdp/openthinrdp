"""selftest.sh: a hardware and system test, to know whether OpenThinRDP runs well here. Runs as root, by itself at the
first start of every device and from Diagnostics.
    selftest.sh          the report on stdout (Markdown, one line a check: OK, WARN or FAIL)
    selftest.sh --save   also in /run/openthinrdp-selftest.md (readable by the kiosk) and in the log folder
Nothing that identifies the device or the network goes into it: no name, address, MAC, serial number or server name, so
it can be published as a hardware report."""

import glob
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

from .. import conf, events, files, hardware, paths, shell
from ..install import stick
from ..net import why
from ..settings import values

SAVED = Path("/run/openthinrdp-selftest.md")
# the order matters: what an address is made of goes before the shorter forms
HIDDEN = (
    (r"([0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}", "<mac>"),
    (r"\b([0-9]{1,3}\.){3}[0-9]{1,3}\b", "<ip>"),
    ("`", ""),
    (r"\b[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b", "<uuid>"),
    (r"\b([0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}\b", "<ip>"),
    (r"\b([0-9a-fA-F]{1,4}:){1,6}:([0-9a-fA-F]{1,4}(:[0-9a-fA-F]{1,4}){0,5})?", "<ip>"),
)


class Report:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.count: Counter[str] = Counter()

    def add(self, level: str, name: str, text: str) -> None:
        self.count[level] += 1
        self.lines.append(f"- `{level:<4}` **{name}**: {text}")

    def check(self, good: bool, name: str, when_good: str, when_not: str, level: str = "WARN") -> None:
        self.add("OK" if good else level, name, when_good if good else when_not)

    def section(self, title: str) -> None:
        self.lines += ([""] if self.lines else []) + [f"### {title}"]


def fw_optional(name: str, folder: Path) -> bool:
    """A firmware file a driver only tries before the one it loads: not missing when that one is on the disk (iwlwifi
    asks for its newest API first and for a debug file no device needs; a Cirrus amplifier for its files per side and
    its tuning)."""
    name = name.removesuffix(".zst").removesuffix(".xz")
    if name == "iwl-debug-yoyo.bin":
        return True
    for wanted, fallback in (
        (r"(iwlwifi-.*-)[0-9]+\.ucode", "{0}[0-9]*.ucode*"),
        (r"(cirrus/cs35l41-.*)-[lr][0-9]\.(bin|wmfw)", "{0}.{1}*"),
        (r"(cirrus/cs35l41-.*)\.bincfg", "{0}.bin*"),
    ):
        if found := re.fullmatch(wanted, name):
            pattern = fallback.format(*(glob.escape(part) for part in found.groups()))
            if glob.glob(f"{glob.escape(str(folder))}/{pattern}"):
                return True
    return False


def missing_firmware(log: str, folder: Path) -> list[str]:
    """What the kernel could not load, without the files that have a fallback; at most 5."""
    said = {
        re.sub(r".*(firmware[^,]*)", r"\1", line)
        for line in log.splitlines()
        if re.search("firmware: failed|direct firmware load .* failed", line, re.IGNORECASE)
    }
    missing = []
    for line in sorted(said):
        name = re.search(r"failed to load ([^ ]+)|load for ([^ ]+) failed", line)
        if not (name and fw_optional(name[1] or name[2], folder)):
            missing.append(line)
    return missing[:5]


def anonymous(lines: list[str], own_words: list[str]) -> list[str]:
    """Kernel messages without addresses, ids, the name and serial number of this computer; the different ones, at most
    8."""
    clean = []
    for line in lines:
        for pattern, instead in HIDDEN:
            line = re.sub(pattern, instead, line)
        for word in own_words:
            line = line.replace(word, "<name>") if len(word) >= 3 else line
        clean.append(line[:140])
    return list(dict.fromkeys(clean))[:8]


def installed() -> bool:
    """Its own initramfs boots it (not the live system of the ISO): GRUB on a PC, the firmware partition of a Raspberry
    Pi."""
    return (Path("/etc/default/grub").is_file() and Path("/boot/grub").is_dir()) or Path(
        "/boot/firmware/config.txt"
    ).is_file()


def system(r: Report) -> None:
    r.section("System")
    version = (files.read(paths.HOME / "VERSION") or "").strip()
    kept = "installed" if installed() else f"live system, settings kept: {stick.status()}"
    r.add("OK", "OpenThinRDP", f"{version}, {kept}")
    freerdp = shell.output("dpkg-query", "-W", "-f", "${Version}", "libfreerdp-client3-3")
    udp = "WITH_RDPEUDP=ON" in shell.output("xfreerdp3", "--buildconfig", env={"HOME": "/root"})
    r.check(
        udp, "FreeRDP", f"{freerdp}, with the UDP transport", f"{freerdp or 'not found'}, without the UDP transport"
    )
    arch = os.environ.get("OTR_ARCH") or shell.output("dpkg", "--print-architecture").strip()
    r.add("OK", "Kernel", f"{os.uname().release}, {arch}")
    uefi = (hardware.SYS / "firmware/efi").is_dir()
    r.add("OK", "Firmware", f"UEFI, Secure Boot {'on' if hardware.secure_boot() else 'off'}" if uefi else "legacy BIOS")


def internal_disks() -> list[str]:
    disks = []
    for line in shell.output("lsblk", "-dnbo", "NAME,SIZE,TRAN,TYPE").splitlines():
        name, size, *bus, kind = line.split()
        if (
            kind == "disk"
            and int(size)
            and bus != ["usb"]
            and not re.search(r"^(loop|sr|zram)|(boot[0-9]|rpmb)$", name)
        ):
            disks.append(f"{name} {int(size) / 1e9:.0f} GB{''.join(f' {b}' for b in bus)}")
    return disks


def the_hardware(r: Report) -> None:
    r.section("Hardware")
    model = hardware.model()
    r.add("OK", "Model", f"{model.vendor} {model.product} {model.version}")
    r.add("OK", "BIOS", f"{model.bios_version} ({model.bios_date})")
    r.add("OK", "Processor", f"{hardware.processor()}, {len(os.sched_getaffinity(0))} threads")
    memory = f"{hardware.memory()['MemTotal'] / 1048576:.1f}"
    r.check(float(memory) >= 1.8, "Memory", f"{memory} GB", f"{memory} GB (2 GB needed)", "FAIL")
    disks = internal_disks()
    r.check(
        bool(disks), "Internal disk", "; ".join(disks), "none found (fine for the live system, 4 GB needed to install)"
    )
    if Path("/dev/tpmrm0").exists() or Path("/dev/tpm0").exists():
        major = hardware.read(hardware.SYS / "class/tpm/tpm0/tpm_version_major")
        r.add("OK", "TPM", f"{ {'2': '2.0', '1': '1.2'}.get(major, major) } (secrets kept in it)")
    else:
        r.add("OK", "TPM", "none (optional: the device works the same)")


def graphics(r: Report) -> None:
    r.section("Graphics and screens")
    cards = sorted((hardware.SYS / "class/drm").glob("card[0-9]"))
    drivers = "".join(f"{name} " for card in cards if (name := hardware.driver(card / "device")))
    listed = [
        line.partition(" ")[2]
        for line in shell.output("lspci", "-nn").splitlines()
        if re.search("vga|display|3d", line, re.IGNORECASE)
    ]
    r.check(
        bool(drivers),
        "Graphics driver",
        drivers + "".join(f"{name} " for name in listed[:2]),
        "no DRM driver: generic framebuffer only",
    )
    screens = "".join(f"{s.name} {s.mode} " for s in hardware.screens())
    r.check(bool(screens), "Screens", screens, "none reported as connected")


def firmware(r: Report) -> None:
    r.section("Firmware and drivers")
    folder = Path(os.environ.get("FW_DIR") or "/lib/firmware")
    missing = missing_firmware(shell.output("journalctl", "-k", "-b", "--no-pager", "-q"), folder)
    r.check(not missing, "Missing firmware", "none", "".join(f"{line};" for line in missing))
    errors = shell.output("journalctl", "-k", "-b", "-p", "err", "--no-pager", "-q").splitlines()
    r.check(not errors, "Kernel errors", "none since boot", f"{len(errors)} since boot (journalctl -k -p err)")
    if errors:
        # which ones: a count alone says nothing to fix
        said = shell.output("journalctl", "-k", "-b", "-p", "err", "--no-pager", "-q", "-o", "cat").splitlines()
        r.lines += [f"    - `{line}`" for line in anonymous(said, [os.uname().nodename, hardware.model().serial])]


def network(r: Report, settings: conf.Layers) -> bool:
    """True when the device has an address: DNS, the Internet and the broker cannot answer without one."""
    r.section("Network")
    found = hardware.network()
    for nic in found.wired:
        link = found.attribute(nic, "carrier") == "1"
        r.check(
            link,
            f"Wired ({found.driver(nic)})",
            f"link up, {found.attribute(nic, 'speed') or '?'} Mbit/s",
            "no link (cable?)",
        )
    for nic in found.wifi:
        r.add("OK", f"Wi-Fi ({found.driver(nic)})", "adapter found")
    if not found.wired + found.wifi:
        r.add("FAIL", "Network card", "none found: a driver or firmware is missing")
    address = "inet" in shell.output("ip", "-4", "-o", "addr", "show", "dev", found.main)
    r.check(address, "IP address", f"yes ({settings.get('NETMODE')})", "none on the main card", "FAIL")
    gateway = hardware.route()[0]
    answers = bool(gateway) and shell.succeeds("ping", "-c1", "-W2", gateway)
    r.check(answers, "Gateway", "answers", "does not answer to ping" if gateway else "none")
    if address:
        r.check(
            shell.succeeds("getent", "ahosts", "deb.debian.org"), "DNS", "names resolve", "names do not resolve", "FAIL"
        )
    else:
        r.add("WARN", "DNS", "not checked: no address")
    r.check(
        why.knock("github.com", 443, 5) == "open",
        "Internet",
        "GitHub reachable (updates)",
        "GitHub not reachable (fine with updates from your own folder)",
    )
    synchronized = shell.output("timedatectl", "show", "-p", "NTPSynchronized", "--value").strip() == "yes"
    r.check(synchronized, "Clock", "synchronized", "not synchronized yet (Kerberos needs the right time)")
    r.check(
        shell.succeeds("systemctl", "is-active", "-q", "openthinrdp-firewall.service"),
        "Firewall",
        "on: SSH and ping come in, and the answers to what the device opened",
        "off: every port of the device is open (journalctl -u openthinrdp-firewall)",
    )
    return address


def sound_and_usb(r: Report) -> None:
    r.section("Sound and USB")
    cards = re.findall(r"^ *[0-9]* \[[^\]]*\]: (\S*)", files.read(hardware.PROC / "asound/cards") or "", re.MULTILINE)
    r.check(bool(cards), "Sound", "".join(f"{c} " for c in sorted(set(cards))), "no sound card")
    controllers = sum(p.kind == "0c03" for p in hardware.pci())
    roots = len(list((hardware.SYS / "bus/usb/devices").glob("usb*")))
    r.add("OK", "USB controllers", f"{controllers} ({roots} root hubs)")
    r.add("OK", "USB devices", "".join(f"{u.ident} {u.name}; " for u in hardware.usb()) or "none")


def remote_desktop(r: Report, settings: conf.Layers, address: bool) -> None:
    r.section("Remote desktop")
    host, port = values.split_port(settings.get("BROKER"))
    number = int(port) if port and values.is_port(port) else 3389
    if not host:
        r.add("WARN", "Broker or PC", "not set yet")
    elif not address:
        r.add("WARN", "Broker or PC", "set, not checked: no address")
    else:
        r.check(
            why.knock(host, number, 4) == "open",
            "Broker or PC",
            f"set, answers on port {number}",
            f"set, does not answer on port {number}",
            "FAIL",
        )
    if not settings.get("MGMT_SHARE"):
        r.add("OK", "Management folder", "not set (optional)")
    else:
        last = (files.read(paths.LOG / "report.log") or "").rstrip("\n").rpartition("\n")[2]
        r.check(
            " sent to " in last,
            "Management folder",
            "set, the last report was sent",
            "set, the last report was not sent (see Diagnostics)",
        )


def run() -> Report:
    r, settings = Report(), conf.Layers()
    system(r)
    the_hardware(r)
    graphics(r)
    firmware(r)
    address = network(r, settings)
    sound_and_usb(r)
    remote_desktop(r, settings, address)
    return r


def main(arguments: list[str]) -> int:
    r = run()
    counted = f"{r.count['OK']} OK, {r.count['WARN']} warnings, {r.count['FAIL']} problems"
    text = (
        "\n".join(["## OpenThinRDP hardware report", "", f"{counted} ({time.strftime('%Y-%m-%d')})", "", *r.lines])
        + "\n"
    )
    sys.stdout.write(text)
    if arguments[:1] == ["--save"]:
        paths.LOG.mkdir(parents=True, exist_ok=True)
        files.write(paths.LOG / "selftest.md", text)
        files.write(SAVED, text)
        events.event(f"hardware test: {counted}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
