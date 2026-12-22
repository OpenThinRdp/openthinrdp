"""The partitions of an installation, decided from the disk and its table: nothing here touches a disk."""
from dataclasses import dataclass
from typing import Any

from .disks import MIB

ESP = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"
BIOS_BOOT = "21686148-6449-6E6F-744E-656564454649"
LINUX = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"
ESP_SIZE = 300 * MIB
BIOS_SIZE = MIB
ROOT_MIN = 1800 * MIB           # what the system and its first updates need: a 4 GB disk has room to spare


class Refused(Exception):
    """The disk does not take this installation; the key of the text that says why, and its values."""

    def __init__(self, key: str, *values: str) -> None:
        super().__init__(key, *values)
        self.key, self.values = key, values


@dataclass(frozen=True)
class Partition:
    role: str                   # "root", "esp" (with a new file system) or "bios" (GRUB's own, no file system)
    script: str                 # its line of sfdisk


def gib(size: int) -> str:
    return f"{size / (1024 * MIB):.1f} GB"


def whole(size: int, efi: bool) -> list[Partition]:
    """The whole disk: the start of the system and the root on the rest. No swap: compressed memory (zram)."""
    first = ESP_SIZE if efi else BIOS_SIZE
    if size < first + ROOT_MIN + 2 * MIB:
        raise Refused("INST_SMALL", gib(first + ROOT_MIN + 2 * MIB))
    start = (Partition("esp", f"size={ESP_SIZE // MIB}MiB, type={ESP}") if efi
             else Partition("bios", f"size={BIOS_SIZE // MIB}MiB, type={BIOS_BOOT}"))
    return [start, Partition("root", f"type={LINUX}")]


def _gaps(table: dict[str, Any], sectors: int, sector: int) -> list[tuple[int, int]]:
    """(start, size) in sectors of the free stretches, aligned to 1 MiB."""
    align = MIB // sector
    first = int(table.get("firstlba", align))
    end = int(table.get("lastlba", min(sectors, 2 ** 32) - 1)) + 1
    gaps, at = [], first
    for part in [*sorted(table.get("partitions", []), key=lambda p: p["start"]), {"start": end, "size": 0}]:
        start = (at + align - 1) // align * align
        stop = part["start"] // align * align
        if stop > start:
            gaps.append((start, stop - start))
        at = max(at, part["start"] + part["size"])
    return gaps


def beside(table: dict[str, Any], size: int, efi: bool) -> list[Partition]:
    """In the largest free stretch of a disk with another system, which stays as it is."""
    label, parts = table.get("label", ""), table.get("partitions", [])
    types = {str(p.get("type", "")).upper() for p in parts}
    gpt = label == "gpt"
    has_esp = ESP in types or "EF" in types
    # the other system starts the way this PC started now, else its boot menu entry would not work
    if not parts or (efi and not has_esp and not gpt) or (not efi and gpt and has_esp):
        raise Refused("INST_OTHER_BOOT")
    sector = int(table.get("sectorsize", 512))
    wanted = []
    if efi and not has_esp:
        wanted.append(("esp", ESP_SIZE, ESP))
    if not efi and gpt and BIOS_BOOT not in types:
        wanted.append(("bios", BIOS_SIZE, BIOS_BOOT))
    extra = sum(size for _, size, _ in wanted)
    start, free = max(_gaps(table, size // sector, sector), key=lambda g: g[1], default=(0, 0))
    if free * sector < extra + ROOT_MIN:
        raise Refused("INST_NO_SPACE", gib(extra + ROOT_MIN))
    wanted.append(("root", free * sector - extra, LINUX if gpt else "83"))
    # an MBR has four places (the extended partition takes one, what is inside it none)
    if not gpt and (label != "dos" or sum(number(p["node"]) <= 4 for p in parts) + len(wanted) > 4):
        raise Refused("INST_FOUR")
    made = []
    for role, bytes_, kind in wanted:
        length = bytes_ // sector
        made.append(Partition(role, f"start={start}, size={length}, type={kind}"))
        start += length
    return made


def number(node: str) -> int:
    """2 of /dev/sda2 and of /dev/nvme0n1p2."""
    return int(node[len(node.rstrip("0123456789")):])


def script(parts: list[Partition], new_label: bool) -> str:
    return "".join(f"{line}\n" for line in (["label: gpt"] if new_label else []) + [p.script for p in parts])


def node(disk: str, number: int) -> str:
    """The device of a partition: /dev/sda2, /dev/nvme0n1p2."""
    return f"{disk}{'p' if disk[-1].isdigit() else ''}{number}"
