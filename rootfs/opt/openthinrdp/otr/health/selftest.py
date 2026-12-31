"""run health.selftest [--save]: a hardware and system test, to know whether OpenThinRDP runs well here. Runs as root,
by itself at the first start of every device and from Diagnostics.
    run health.selftest          the report on stdout (Markdown, one line a check: OK, WARN or FAIL)
    run health.selftest --save   also in /run/openthinrdp-selftest.md (readable by the kiosk) and in the log folder
Nothing that identifies the device or the network goes into it: no name, address, MAC, serial number or server name, so
it can be published as a hardware report."""

import glob
import os
import re
import sys
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from .. import conf, device, events, files, hardware, net, paths, proxy, shell, steps
from ..install import stick
from ..net import ports
from ..settings import values
from ..updates import packages

FIRMWARE = Path("/lib/firmware")
# the order matters: what an address is made of goes before the shorter forms
HIDDEN = (
    (r"([0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}", "<mac>"),
    (r"\b([0-9]{1,3}\.){3}[0-9]{1,3}\b", "<ip>"),
    ("`", ""),
    (r"\b[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b", "<uuid>"),
    (r"\b([0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}\b", "<ip>"),
    (r"\b([0-9a-fA-F]{1,4}:){1,6}:([0-9a-fA-F]{1,4}(:[0-9a-fA-F]{1,4}){0,5})?", "<ip>"),
)

MEMORY_LEAST = 1.4  # GB Linux sees of a device with 2 GB (seen: 1.5 to 1.9; with 1 GB under 1)


class Report:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.count: Counter[str] = Counter()
        self.has_address = False  # DNS, the Internet and the broker cannot answer without one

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
        for line in files.lines(log)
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


def system(r: Report, _settings: conf.Layers) -> None:
    r.section("System")
    version = device.version()
    kept = "installed" if device.installed() else f"live system, settings kept: {stick.status()}"
    r.add("OK", "OpenThinRDP", f"{version}, {kept}")
    freerdp = device.freerdp()
    r.check(
        packages.new_enough(freerdp),
        "FreeRDP",
        freerdp,
        f"{freerdp or 'not found'}, not the one this version needs",
    )
    arch = device.architecture()
    r.add("OK", "Kernel", f"{os.uname().release}, {arch}")
    secure = f"UEFI, Secure Boot {'on' if hardware.secure_boot() else 'off'}"
    r.add("OK", "Firmware", secure if hardware.uefi() else "legacy BIOS")


def internal_disks() -> list[str]:
    disks = []
    for line in files.lines(shell.output("lsblk", "-dnbo", "NAME,SIZE,TRAN,TYPE")):
        name, size, *bus, kind = line.split()
        if (
            kind == "disk"
            and int(size)
            and bus != ["usb"]
            and not re.search(r"^(loop|sr|zram)|(boot[0-9]|rpmb)$", name)
        ):
            disks.append(f"{name} {int(size) / 1e9:.0f} GB{''.join(f' {b}' for b in bus)}")
    return disks


def the_hardware(r: Report, _settings: conf.Layers) -> None:
    r.section("Hardware")
    model = hardware.model()
    r.add("OK", "Model", f"{model.vendor} {model.product} {model.version}")
    r.add("OK", "BIOS", f"{model.bios_version} ({model.bios_date})")
    r.add("OK", "Processor", f"{hardware.processor()}, {len(os.sched_getaffinity(0))} threads")
    memory = round(hardware.memory()["MemTotal"] / 1048576, 1)
    # a device with 2 GB installed shows less: the graphics built into the processor keep a part of it
    r.check(memory >= MEMORY_LEAST, "Memory", f"{memory} GB", f"{memory} GB (2 GB of RAM needed)", "FAIL")
    disks = internal_disks()
    r.check(
        bool(disks), "Internal disk", "; ".join(disks), "none found (fine for the live system, 4 GB needed to install)"
    )
    if hardware.tpm():
        major = hardware.read(hardware.SYS / "class/tpm/tpm0/tpm_version_major")
        r.add("OK", "TPM", f"{ {'2': '2.0', '1': '1.2'}.get(major, major) } (secrets kept in it)")
    else:
        r.add("OK", "TPM", "none (optional: the device works the same)")


def graphics(r: Report, _settings: conf.Layers) -> None:
    r.section("Graphics and screens")
    cards = sorted((hardware.SYS / "class/drm").glob("card[0-9]"))
    drivers = "".join(f"{name} " for card in cards if (name := hardware.driver(card / "device")))
    listed = [
        line.partition(" ")[2]
        for line in files.lines(shell.output("lspci", "-nn"))
        if re.search("vga|display|3d", line, re.IGNORECASE)
    ]
    r.check(
        bool(drivers),
        "Graphics driver",
        drivers + "".join(f"{name} " for name in listed[:2]),
        "no DRM driver: generic framebuffer only",
    )
    screens = "".join(f"{s} " for s in hardware.screens())
    r.check(bool(screens), "Screens", screens, "none reported as connected")


def firmware(r: Report, _settings: conf.Layers) -> None:
    r.section("Firmware and drivers")
    log = shell.run("journalctl", "-k", "-b", "--no-pager", "-q")
    if log.returncode:
        r.add("WARN", "Kernel log", "not read: missing firmware and errors not checked")
        return
    missing = missing_firmware(log.stdout, FIRMWARE)
    r.check(not missing, "Missing firmware", "none", "".join(f"{line};" for line in missing))
    errors = files.lines(shell.output("journalctl", "-k", "-b", "-p", "err", "--no-pager", "-q", "-o", "cat"))
    r.check(not errors, "Kernel errors", "none since boot", f"{len(errors)} since boot (journalctl -k -p err)")
    if errors:
        # which ones: a count alone says nothing to fix
        r.lines += [f"    - `{line}`" for line in anonymous(errors, [os.uname().nodename, hardware.model().serial])]


def internet(r: Report, settings: conf.Layers) -> None:
    """GitHub, the way the programs of the device go."""
    through = bool(proxy.read(settings.get("PROXY")))
    how = proxy.reach(settings, "github.com", seconds=5)
    way = " through the proxy" if through else ""
    why = f": the proxy {proxy.SAID[how]}" if how in proxy.SAID else ""  # never its address: the report is anonymous
    r.check(
        how == proxy.YES,
        "Internet",
        f"GitHub reachable{way} (updates)",
        f"GitHub not reachable{way}{why} (fine with updates from your own folder)",
    )


def network(r: Report, settings: conf.Layers) -> None:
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
    r.has_address = bool(net.address(found.main))
    r.check(r.has_address, "IP address", f"yes ({settings.get('NETMODE')})", "none on the main card", "FAIL")
    gateway = hardware.route()[0]
    answers = bool(gateway) and shell.succeeds("ping", "-c1", "-W2", gateway)
    r.check(answers, "Gateway", "answers", "does not answer to ping" if gateway else "none")
    through = bool(proxy.read(settings.get("PROXY")))  # behind a proxy the names of the Internet may not resolve
    if r.has_address:
        resolved = shell.succeeds("getent", "ahosts", "deb.debian.org")
        r.check(resolved, "DNS", "names resolve", "names do not resolve", "WARN" if through else "FAIL")
    else:
        r.add("WARN", "DNS", "not checked: no address")
    internet(r, settings)
    synchronized = shell.output("timedatectl", "show", "-p", "NTPSynchronized", "--value").strip() == "yes"
    r.check(synchronized, "Clock", "synchronized", "not synchronized yet (Kerberos needs the right time)")
    r.check(
        shell.active("openthinrdp-firewall.service"),
        "Firewall",
        "on: SSH and ping come in, and the answers to what the device opened",
        "off: every port of the device is open (journalctl -u openthinrdp-firewall)",
    )


def sound_and_usb(r: Report, _settings: conf.Layers) -> None:
    r.section("Sound and USB")
    cards = re.findall(r"^ *[0-9]* \[[^\]]*\]: (\S*)", files.read(hardware.PROC / "asound/cards") or "", re.MULTILINE)
    r.check(bool(cards), "Sound", "".join(f"{c} " for c in sorted(set(cards))), "no sound card")
    controllers = sum(p.kind == "0c03" for p in hardware.pci())
    roots = len(list((hardware.SYS / "bus/usb/devices").glob("usb*")))
    r.add("OK", "USB controllers", f"{controllers} ({roots} root hubs)")
    r.add("OK", "USB devices", "".join(f"{u}; " for u in hardware.usb()) or "none")


def remote_desktop(r: Report, settings: conf.Layers) -> None:
    r.section("Remote desktop")
    host, port = values.host_port(settings.get("BROKER"))
    if not host:
        r.add("WARN", "Broker or PC", "not set yet")
    elif not r.has_address:
        r.add("WARN", "Broker or PC", "set, not checked: no address")
    else:
        r.check(
            ports.knock(host, port, 4) == "open",
            "Broker or PC",
            f"set, answers on port {port}",
            f"set, does not answer on port {port}",
            "FAIL",
        )
    if not settings.get("MGMT_SHARE"):
        r.add("OK", "Management folder", "not set (optional)")
    else:
        # how the last report went: other lines may follow that
        said = files.lines(files.read(paths.LOG / "report.log"))
        went = [line for line in said if " sent to " in line or " ERROR: " in line]
        r.check(
            bool(went) and " sent to " in went[-1],
            "Management folder",
            "set, the last report was sent",
            "set, the last report was not sent (see Diagnostics)",
        )


def run() -> Report:
    r = Report()
    checks: tuple[Callable[[Report, conf.Layers], None], ...]
    checks = (system, the_hardware, graphics, firmware, network, sound_and_usb, remote_desktop)
    if (settings := conf.for_a_program()) is None:
        r.add("FAIL", "Settings", "cannot be read: what depends on them is not checked")
        settings, checks = conf.Layers(()), (system, the_hardware, graphics, firmware, sound_and_usb)
    # one that cannot be checked is said in the events, the report is made all the same
    steps.each("hardware test", checks, r, settings)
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
        files.write(paths.LOG / paths.SELFTEST_LOG, text)
        files.write(paths.SELFTEST, text)
        events.event(f"hardware test: {counted}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
