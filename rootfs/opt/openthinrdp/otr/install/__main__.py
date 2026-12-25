"""The installer, started by openthinrdp-install.service from the entries of the boot menu of the ISO:
otr.install=disk (asks before erasing), alongside (only the free space), unattended (no question when the disk is
certain). Answers of build.conf in /etc/openthinrdp/install.conf: AUTO_INSTALL, INSTALL_DISK, LOCALE."""

import re
import time
from pathlib import Path

from .. import conf, files, hardware, paths, shell
from ..texts import Texts
from . import disks, layout, system
from .ui import Console

ANSWERS = paths.ETC / "install.conf"
RESTART_AFTER = 10


def option(cmdline: str, key: str) -> str:
    return next((word.partition("=")[2] for word in cmdline.split() if word.startswith(f"{key}=")), "")


def choose(console: Console, found: list[disks.Disk], mode: str, named: str) -> disks.Disk | None:
    """The disk to install on, asked for as much as the mode and the answers leave to ask."""

    def line(disk: disks.Disk) -> str:
        card = f" ({console.texts.show('INST_CARD')})" if disk.card else ""
        return f"{disk.path}  {layout.gib(disk.size)}  {disk.model}{card}"

    if not found:
        raise layout.Refused("INST_NO_DISK")
    disk = disks.automatic(found, named)
    if named and not disk:
        raise layout.Refused("INST_NAMED", named)
    if disk and mode == "unattended":
        return disk
    if not disk:
        number = console.choose(console.texts.show("INST_CHOOSE"), [line(d) for d in found])
        if not number:
            return None
        disk = found[number - 1]
    heading, yes = ("INST_ALONGSIDE", "INST_YES_ALONGSIDE") if mode == "alongside" else ("INST_ERASE", "INST_YES_ERASE")
    return (
        disk if console.choose(f"{console.texts.show(heading)}\n\n  {line(disk)}", [console.texts.show(yes)]) else None
    )


def answers(console: Console) -> dict[str, str]:
    """AUTO_INSTALL=no: what the person may set on the installed system."""
    keyboard = conf.parse(files.read(Path("/etc/default/keyboard"))).get("XKBLAYOUT", "").strip('"') or "us"
    zone = files.value(Path("/etc/timezone")) or "Etc/UTC"
    while True:
        keyboard = console.ask("F_KEYBOARD", keyboard)
        if re.fullmatch("[a-z]+", keyboard):  # the name of a layout
            break
        console.say("BAD_KEYBOARD")
    while True:
        zone = console.ask("F_TZ", zone)
        if (paths.ZONES / zone).is_file() and ".." not in zone and not zone.startswith("/"):
            break
        console.say("BAD_TZ")
    while True:
        password = console.secret("INST_PASSWORD")
        if not password or password == console.secret("INST_PASSWORD_AGAIN"):
            return {"keyboard": keyboard, "zone": zone, "password": password}
        console.say("BAD_PASSWORD")


def apply_answers(given: dict[str, str]) -> None:
    keyboard = system.TARGET / "etc/default/keyboard"
    lines = [
        f'XKBLAYOUT="{given["keyboard"]}"' if line.startswith("XKBLAYOUT=") else line
        for line in (files.read(keyboard) or "").splitlines()
    ]
    files.write(keyboard, "".join(f"{line}\n" for line in lines))
    files.write(system.TARGET / "etc/timezone", f"{given['zone']}\n")
    system.run("ln", "-sfn", f"{paths.ZONES}/{given['zone']}", system.TARGET / "etc/localtime")
    if given["password"]:
        system.chroot("chpasswd", stdin=f"otradmin:{given['password']}\n")


def install(console: Console, disk: disks.Disk, alongside: bool, efi: bool, given: dict[str, str]) -> None:
    console.say("INST_STEP_PARTITIONS")
    if alongside:
        system.clear_unfinished(disk.path)
        parts = layout.beside(system.table(disk.path), disk.size, efi)
    else:
        parts = layout.whole(disk.size, efi)
    made = system.file_systems(system.write_table(disk.path, parts, not alongside), disk.path)
    with system.mounted(made, efi):
        console.say("INST_STEP_COPY")
        system.copy(made, efi)
        if alongside:  # the boot menu keeps Windows in it (otr/boot_menu.py)
            (system.TARGET / "var/lib/openthinrdp/.dualboot").touch()
        if given:
            apply_answers(given)
        console.say("INST_STEP_BOOT")
        system.boot_loader(disk.path, efi, alongside)
        console.say("INST_STEP_FINISH")
        system.finish(medium_device())
    system.complete(made)


def medium_device() -> str:
    return system.run("findmnt", "-no", "SOURCE", system.MEDIUM).strip()


def language(answers_file: dict[str, str]) -> str:
    # LANGUAGE=en of the project counts as not chosen: the installer speaks the language of the build
    chosen = conf.Layers((paths.CONF, paths.SITE)).get("LANGUAGE") or answers_file.get("LOCALE", "en")[:2]
    return "en" if chosen == "zh" else chosen  # the text console has no Chinese characters


def end(console: Console) -> None:
    """After an installation that did not happen, the person restarts or shuts the PC down."""
    chosen = console.choose("", [console.texts.show("RESTART"), console.texts.show("SHUTDOWN")], cancel=False)
    shell.code("systemctl", "reboot" if chosen == 1 else "poweroff")


def main() -> None:
    answers_file = conf.parse(files.read(ANSWERS))
    console = Console(Texts(language(answers_file)))
    cmdline = files.read(Path("/proc/cmdline")) or ""
    mode = option(cmdline, "otr.install")
    system.LOG.parent.mkdir(parents=True, exist_ok=True)
    shell.code("stty", "-isig", "eof", "undef")  # no Ctrl+C or Ctrl+D in the middle of a disk
    print("\033[2J\033[H", end="")
    console.say("INST_TITLE")
    try:
        busy = disks.used(hardware.SYS, files.read(Path("/proc/mounts")) or "", files.read(Path("/proc/swaps")) or "")
        found = disks.internal(hardware.SYS, busy)
        given = answers(console) if answers_file.get("AUTO_INSTALL") == "no" else {}
        disk = choose(console, found, mode, option(cmdline, "otr.disk") or answers_file.get("INSTALL_DISK", ""))
        if not disk:
            console.say("INST_CANCELLED")
            end(console)
            return
        install(console, disk, mode == "alongside", hardware.uefi(), given)
    except layout.Refused as why:
        console.say(why.key, *why.values)
        console.say("INST_CANCELLED")
        end(console)
    except (system.Failed, OSError, ValueError) as why:
        console.say("INST_FAILED", str(why))
        console.say("INST_AGAIN", str(system.LOG))
        end(console)
    else:
        console.say("INST_DONE", str(RESTART_AFTER))
        time.sleep(RESTART_AFTER)
        shell.code("systemctl", "reboot")


if __name__ == "__main__":
    main()
