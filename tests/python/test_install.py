"""The installer: which disk may be erased, the partitions, the questions, the boot loader of the firmware."""

import shutil
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from install_room import GIB
from otr.install import disks, layout, system


class Machine(unittest.TestCase):
    """A fake /sys."""

    def setUp(self) -> None:
        self.sys = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.sys)
        (self.sys / "class/block").mkdir(parents=True)

    def disk(self, name: str, bus: str, size: int = 32 * GIB, **marks: str) -> Path:
        """MARKS: removable, ro, card (the type of a card)."""
        said = {"removable": "0", "ro": "0", "card": ""} | marks
        device = self.sys / "devices" / bus / "block" / name
        (device / "device").mkdir(parents=True)
        files = (("size", str(size // 512)), ("removable", said["removable"]), ("ro", said["ro"]))
        for file, value in (*files, ("device/type", said["card"])):
            (device / file).write_text(value + "\n", encoding="utf-8")
        (self.sys / "class/block" / name).symlink_to(device)
        return device

    def partition(self, disk: Path, name: str) -> None:
        (disk / name).mkdir()
        (disk / name / "partition").write_text("1\n", encoding="utf-8")
        (self.sys / "class/block" / name).symlink_to(disk / name)

    def found(self, busy: tuple[str, ...] = ()) -> list[str]:
        return [d.path for d in disks.internal(self.sys, set(busy))]

    def test_only_what_is_surely_inside(self) -> None:
        self.disk("sda", "pci0/ata1")
        self.disk("sdb", "pci0/usb1/1-1")
        self.disk("sdc", "pci0/ata2", removable="1")
        self.disk("sdd", "pci0/ata3", ro="1")
        self.disk("sde", "platform/host6/session1")
        self.disk("sr0", "pci0/ata4")
        self.disk("loop0", "virtual")
        self.disk("sdf", "pci0/ata5", size=0)
        box = self.disk("nvme1n1", "pci0/0000:05:00.0")
        (box.parent.parent / "removable").write_text("removable\n", encoding="utf-8")  # Thunderbolt
        self.disk("mmcblk0", "platform/mmc0", card="MMC")
        self.disk("mmcblk0boot0", "platform/mmc0boot", card="MMC")
        self.assertEqual(self.found(), ["/dev/mmcblk0", "/dev/sda"])
        self.assertEqual([d.card for d in disks.internal(self.sys, set())], [False, False])

    def test_the_stick_and_disks_in_use_are_left_alone(self) -> None:
        stick = self.disk("sda", "pci0/ata1")  # an installation medium that looks internal
        self.partition(stick, "sda1")
        self.disk("sdb", "pci0/ata2")
        other = self.disk("sdc", "pci0/ata3")
        self.partition(other, "sdc2")
        busy = disks.used(
            self.sys,
            "/dev/sda1 /run/live/medium iso9660 ro 0 0\ntmpfs /run tmpfs rw 0 0\n",
            "Filename Type\n/dev/sdc2 partition\n",
        )
        self.assertEqual(busy, {"sda", "sdc"})
        self.assertEqual(self.found(tuple(busy)), ["/dev/sdb"])

    def test_which_disk_is_taken_without_asking(self) -> None:
        a, b, sd = (
            disks.Disk(p, GIB, "", c) for p, c in (("/dev/sda", False), ("/dev/sdb", False), ("/dev/mmcblk1", True))
        )
        for found, named, taken in (
            ([a], "", a),
            ([sd, a], "", a),
            ([a, b], "", None),
            ([sd], "", None),
            ([], "", None),
            ([a, b], "/dev/sdb", b),
            ([a], "/dev/sdz", None),
            ([sd], "/dev/mmcblk1", sd),
        ):
            self.assertEqual(disks.automatic(found, named), taken, (found, named))

    def test_a_disk_named_by_a_link_that_does_not_change(self) -> None:
        """/dev/disk/by-id/...: /dev/nvme0n1 may be another disk at the next start."""
        real = self.sys / "nvme0n1"
        real.write_text("")
        link = self.sys / "by-id-of-it"
        link.symlink_to(real)
        other = self.sys / "nvme1n1"
        other.write_text("")
        found = [disks.Disk(str(path), GIB, "", False) for path in (other, real)]
        self.assertEqual(disks.automatic(found, str(link)), found[1])
        self.assertIsNone(disks.automatic(found[:1], str(link)))  # the link of a disk that is no target

    def test_a_card_is_told_from_an_emmc(self) -> None:
        self.disk("mmcblk1", "platform/mmc1", card="SD")
        self.assertTrue(disks.internal(self.sys, set())[0].card)


class Plans(unittest.TestCase):
    def refused(self, key: str, *args: object) -> None:
        with self.assertRaises(layout.Refused) as why:
            layout.beside(*args)  # type: ignore[arg-type]  # the rows of the table, passed on
        self.assertEqual(why.exception.key, key)

    @staticmethod
    def windows(label: str, *types: str, size: int = 40 * GIB) -> dict[str, object]:
        """A table with one partition of each type, 4 GiB each, from the start of the disk."""
        step = 4 * GIB // 512
        return {
            "label": label,
            "sectorsize": 512,
            **({"firstlba": 2048, "lastlba": size // 512 - 34} if label == "gpt" else {}),
            "partitions": [
                {"node": f"/dev/sda{n + 1}", "start": 2048 + n * step, "size": step, "type": t}
                for n, t in enumerate(types)
            ],
        }

    def test_the_whole_disk(self) -> None:
        self.assertEqual([p.role for p in layout.whole(4 * 10**9, True)], ["esp", "root"])  # a 4 GB disk
        self.assertEqual([p.role for p in layout.whole(4 * 10**9, False)], ["bios", "root"])
        self.assertRaises(layout.Refused, layout.whole, GIB, True)

    def test_beside_another_system(self) -> None:
        roles: Callable[[Any, bool], list[str]] = lambda table, efi: [
            p.role for p in layout.beside(table, 40 * GIB, efi)
        ]
        self.assertEqual(roles(self.windows("gpt", layout.ESP, "X"), True), ["root"])  # Windows' EFI partition is used
        self.assertEqual(roles(self.windows("gpt", "X"), True), ["esp", "root"])
        self.assertEqual(roles(self.windows("dos", "7"), False), ["root"])
        self.assertEqual(roles(self.windows("gpt", "X"), False), ["bios", "root"])
        line = layout.beside(self.windows("dos", "7", "7"), 40 * GIB, False)[0].script
        self.assertEqual(line, f"start={2048 + 8 * GIB // 512}, size={(40 - 8) * GIB // 512 - 2048}, type=83")

    def test_the_fourth_place_of_an_mbr_is_used(self) -> None:
        parts = layout.beside(self.windows("dos", "7", "7", "7"), 40 * GIB, False)
        self.assertEqual([p.role for p in parts], ["root"])

    def test_what_is_refused(self) -> None:
        self.refused("INST_NO_SPACE", self.windows("dos", "7", "7"), 9 * GIB, False)
        self.refused("INST_FOUR", self.windows("dos", "7", "7", "7", "7"), 40 * GIB, False)
        self.refused("INST_OTHER_BOOT", self.windows("dos", "7"), 40 * GIB, True)  # Windows starts the BIOS way
        self.refused("INST_OTHER_BOOT", self.windows("gpt", layout.ESP), 40 * GIB, False)  # and here the UEFI way
        self.refused("INST_OTHER_BOOT", {}, 40 * GIB, False)  # no other system

    def test_a_size_is_written_as_the_label_of_a_disk_says_it(self) -> None:
        self.assertEqual(layout.gb(500 * 10**9), "500.0 GB")

    def test_partition_names(self) -> None:
        self.assertEqual((layout.node("/dev/sda", 2), layout.node("/dev/nvme0n1", 2)), ("/dev/sda2", "/dev/nvme0n1p2"))
        self.assertEqual(layout.number("/dev/mmcblk0p12"), 12)


@unittest.skipUnless(shutil.which("sfdisk"), "sfdisk needed")
class OnAFile(unittest.TestCase):
    """The partition tables written by sfdisk on a file standing for a disk."""

    def setUp(self) -> None:
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        self.disk = str(folder / "disk.img")
        with open(self.disk, "wb") as image:
            image.write(b"\xeb" * 440)
            image.truncate(8 * GIB)
        real = system.run
        fakes.patch_all(
            self,
            (
                (system, "LOG", folder / "install.log"),
                (system, "run", lambda *c, **k: "" if c[0] == "udevadm" else real(*c, **k)),
            ),
        )

    def types(self) -> list[str]:
        return [p["type"] for p in system.table(self.disk)["partitions"]]

    def test_whole_uefi_then_beside_then_again_after_a_failure(self) -> None:
        made = system.write_table(self.disk, layout.whole(8 * GIB, True), True)
        self.assertEqual((sorted(made), self.types()), (["esp", "root"], [layout.ESP, layout.LINUX]))
        with open(self.disk, "rb") as image:
            self.assertEqual(image.read(440), bytes(440))  # the old boot code is gone
        system.run("sfdisk", "--delete", self.disk, "2")
        system.write_table(self.disk, layout.beside(system.table(self.disk), 8 * GIB, True), False)
        self.assertEqual(self.types(), [layout.ESP, layout.LINUX])
        # the root of an installation cut short goes, whatever is not stays
        with mock.patch.object(system, "_blkid", lambda part, *_: system.UNFINISHED if part.endswith("2") else "vfat"):
            system.clear_unfinished(self.disk)
        self.assertEqual(self.types(), [layout.ESP])

    def test_bios_disk_is_marked_active(self) -> None:
        system.write_table(self.disk, layout.whole(8 * GIB, False), True)
        with open(self.disk, "rb") as image:
            image.seek(446)
            self.assertEqual(image.read(1), b"\x80")
        self.assertEqual(self.types(), [layout.BIOS_BOOT, layout.LINUX])


if __name__ == "__main__":
    unittest.main()
