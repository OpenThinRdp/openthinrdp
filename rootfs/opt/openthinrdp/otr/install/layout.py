"""The partitions of an installation, decided from the disk and its table: nothing here touches a disk."""

from dataclasses import dataclass
from typing import Any

from .. import files
from .disks import MIB

ESP = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"
BIOS_BOOT = "21686148-6449-6E6F-744E-656564454649"
LINUX = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"
NAME = "OpenThinRDP"  # of our root partition on a GPT
ESP_SIZE = 300 * MIB
BIOS_SIZE = MIB
ROOT_MIN = 1800 * MIB  # what the system and its first updates need: a 4 GB disk has room to spare


class Refused(Exception):
    """The disk does not take this installation; the key of the text that says why, and its values."""

    def __init__(self, key: str, *values: str) -> None:
        super().__init__(key, *values)
        self.key, self.values = key, values


@dataclass(frozen=True)
class Partition:
    role: str  # "root", "esp" (with a new file system) or "bios" (GRUB's own, no file system)
    script: str  # its line of sfdisk


def gb(size: int) -> str:
    """As the label of a disk says it."""
    return f"{size / 10**9:.1f} GB"


def whole(size: int, efi: bool) -> list[Partition]:
    """The whole disk: the start of the system and the root on the rest. No swap: compressed memory (zram)."""
    first = ESP_SIZE if efi else BIOS_SIZE
    if size < first + ROOT_MIN + 2 * MIB:
        raise Refused("INST_SMALL", gb(first + ROOT_MIN + 2 * MIB))
    start = (
        Partition("esp", f"size={ESP_SIZE // MIB}MiB, type={ESP}")
        if efi
        else Partition("bios", f"size={BIOS_SIZE // MIB}MiB, type={BIOS_BOOT}")
    )
    return [start, Partition("root", f"type={LINUX}")]


def _gaps(table: dict[str, Any], sectors: int, sector: int) -> list[tuple[int, int]]:
    """(start, size) in sectors of the free stretches, aligned to 1 MiB."""
    align = MIB // sector
    first = int(table.get("firstlba", align))
    end = int(table.get("lastlba", min(sectors, 2**32) - 1)) + 1
    gaps, at = [], first
    for part in [*sorted(table.get("partitions", []), key=lambda p: p["start"]), {"start": end, "size": 0}]:
        start = (at + align - 1) // align * align
        stop = part["start"] // align * align
        if stop > start:
            gaps.append((start, stop - start))
        at = max(at, part["start"] + part["size"])
    return gaps


def _types(table: dict[str, Any]) -> set[str]:
    return {str(p.get("type", "")).upper() for p in table.get("partitions", [])}


def _other_boot(table: dict[str, Any], efi: bool) -> bool:
    """The other system starts another way than this PC did now: its boot menu entry would not work."""
    types = _types(table)
    gpt, has_esp = table.get("label", "") == "gpt", ESP in types or "EF" in types
    return not types or (efi and not has_esp and not gpt) or (not efi and gpt and has_esp)


def _needed(table: dict[str, Any], efi: bool) -> list[tuple[str, int, str]]:
    """(role, bytes, type) of what the system needs to start, besides its root."""
    types = _types(table)
    if efi and ESP not in types and "EF" not in types:
        return [("esp", ESP_SIZE, ESP)]
    if not efi and table.get("label") == "gpt" and BIOS_BOOT not in types:
        return [("bios", BIOS_SIZE, BIOS_BOOT)]
    return []


def _mbr_full(table: dict[str, Any], added: int) -> bool:
    """An MBR has four places (the extended partition takes one, what is inside it none)."""
    used = sum(number(p["node"]) <= 4 for p in table.get("partitions", []))
    return table.get("label") != "dos" or used + added > 4


def _laid(wanted: list[tuple[str, int, str]], start: int, sector: int) -> list[Partition]:
    """One after the other from START."""
    made = []
    for role, size, kind in wanted:
        length = size // sector
        made.append(Partition(role, f"start={start}, size={length}, type={kind}"))
        start += length
    return made


def beside(table: dict[str, Any], size: int, efi: bool) -> list[Partition]:
    """In the largest free stretch of a disk with another system, which stays as it is."""
    if not table.get("partitions") or _other_boot(table, efi):
        raise Refused("INST_OTHER_BOOT")
    sector, gpt = int(table.get("sectorsize", 512)), table.get("label") == "gpt"
    wanted = _needed(table, efi)
    extra = sum(size for _, size, _ in wanted)
    start, free = max(_gaps(table, size // sector, sector), key=lambda g: g[1], default=(0, 0))
    if free * sector < extra + ROOT_MIN:
        raise Refused("INST_NO_SPACE", gb(extra + ROOT_MIN))
    wanted.append(("root", free * sector - extra, f'{LINUX}, name="{NAME}"' if gpt else "83"))
    if not gpt and _mbr_full(table, len(wanted)):
        raise Refused("INST_FOUR")
    return _laid(wanted, start, sector)


def number(node: str) -> int:
    """2 of /dev/sda2 and of /dev/nvme0n1p2."""
    return int(node[len(node.rstrip("0123456789")) :])


def script(parts: list[Partition], new_label: bool) -> str:
    return "".join(f"{line}\n" for line in (["label: gpt"] if new_label else []) + [p.script for p in parts])


def node(disk: str, partition: int) -> str:
    """The device of a partition: /dev/sda2, /dev/nvme0n1p2."""
    return f"{disk}{'p' if files.digits(disk[-1]) else ''}{partition}"
