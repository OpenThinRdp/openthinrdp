"""The installer: which disk may be erased, the partitions, the questions, the boot loader of the firmware."""

import io
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import ClassVar
from unittest import mock

import fakes
from otr import texts
from otr.install import __main__ as installer
from otr.install import disks, layout, site, system, ui

GIB = 1024**3


class Machine(unittest.TestCase):
    """A fake /sys."""

    def setUp(self) -> None:
        self.sys = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.sys)
        (self.sys / "class/block").mkdir(parents=True)

    def disk(
        self, name: str, bus: str, size: int = 32 * GIB, removable: str = "0", ro: str = "0", card: str = ""
    ) -> Path:
        device = self.sys / "devices" / bus / "block" / name
        (device / "device").mkdir(parents=True)
        for file, value in (("size", str(size // 512)), ("removable", removable), ("ro", ro), ("device/type", card)):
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
            layout.beside(*args)  # type: ignore[arg-type]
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
        roles = lambda table, efi: [p.role for p in layout.beside(table, 40 * GIB, efi)]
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


class Kept(unittest.TestCase):
    """What is on the disk is judged only from an answer: a tool that failed says nothing about it."""

    TABLE: ClassVar[dict[str, object]] = {
        "partitions": [{"node": "/dev/sda1", "type": layout.ESP}, {"node": "/dev/sda2", "type": layout.LINUX}]
    }

    def made(self, probe: tuple[int, str, str]) -> list[str]:
        """The file systems made beside Windows, when blkid answers PROBE about its EFI partition."""
        ran: list[str] = []
        answer = subprocess.CompletedProcess([], probe[0], probe[1], probe[2])  # type: ignore[var-annotated]
        with (
            mock.patch.object(system, "table", lambda _: self.TABLE),
            mock.patch.object(system, "run", lambda *c, **_: ran.append(str(c[0])) or ""),
            mock.patch.object(system.shell, "run", lambda *_, **__: answer),
            mock.patch.object(system, "_read_both_ends", lambda _: None),
        ):
            system.file_systems({"root": "/dev/sda2"}, "/dev/sda")
        return ran

    def test_the_efi_partition_of_another_system_is_never_formatted_on_a_guess(self) -> None:
        self.assertEqual(self.made((0, "vfat\n", "")), ["mkfs.ext4"])
        self.assertEqual(self.made((0, "", "")), ["mkfs.ext4"])  # something is on it, of no type blkid names
        self.assertEqual(self.made((2, "", "")), ["mkfs.vfat", "mkfs.ext4"])
        for probe in ((4, "", ""), (2, "", "blkid: cannot open"), (127, "", "timed out")):
            with self.subTest(probe), self.assertRaises(system.Failed):
                self.made(probe)

    def test_a_disk_without_an_efi_partition_has_no_debian_to_look_for(self) -> None:
        with (
            mock.patch.object(system, "table", lambda _: {}),
            mock.patch.object(system, "run", lambda *c, **_: self.fail(f"run: {c}")),
        ):
            system.refuse_other_debian("/dev/sda")

    def test_a_partition_that_cannot_be_read_is_not_blank(self) -> None:
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        part, nothing = folder / "part", folder / "nothing"
        part.write_bytes(bytes(3 * layout.MIB))
        nothing.touch()
        silent = subprocess.CompletedProcess([], 2, "", "")  # what blkid answers of a disk with read errors too
        with mock.patch.object(system.shell, "run", lambda *_, **__: silent):
            self.assertTrue(system.blank(str(part)))
            for unread in (folder / "gone", nothing, folder):
                with self.subTest(unread.name), self.assertRaises(system.Failed):
                    system.blank(str(unread))

    def test_a_root_cut_before_its_file_system_frees_its_space_for_the_next_try(self) -> None:
        parts = [("/dev/sda1", "", True), ("/dev/sda2", "OpenThinRDP", False), ("/dev/sda3", "OpenThinRDP", True)]
        table = {"partitions": [{"node": node, "name": name} for node, name, _ in parts]}
        empty = {node for node, _, blank in parts if blank}
        deleted: list[str] = []
        with (
            mock.patch.object(system, "table", lambda _: table),
            mock.patch.object(system, "_blkid", lambda *_: ""),
            mock.patch.object(system, "blank", lambda part: part in empty),
            mock.patch.object(system, "run", lambda *c, **_: deleted.append(str(c[-1])) or ""),
        ):
            system.clear_unfinished("/dev/sda")
        self.assertEqual(deleted, ["3"])  # ours and empty: not Windows', not ours with a system on it
        windows = {"label": "gpt", "partitions": [{"node": "/dev/sda1", "type": layout.ESP, "start": 2048, "size": 9}]}
        self.assertIn('name="OpenThinRDP"', layout.beside(windows, 40 * GIB, True)[-1].script)

    def test_an_fstab_without_the_name_of_the_root_is_no_installation(self) -> None:
        with (
            mock.patch.object(system, "run", lambda *_, **__: ""),
            mock.patch.object(system, "_blkid", lambda *_: ""),
            self.assertRaises(system.Failed),
        ):
            system.copy({"root": "/dev/sda2"}, False)


class SiteOfTheStick(unittest.TestCase):
    def test_the_pin_of_the_site_stays_until_the_new_settings_are_there(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            etc = Path(folder)
            (etc / "settings-pin-site").write_text("old")
            with (
                mock.patch.object(site.paths, "ETC", etc),
                mock.patch.object(site.pin, "SITE", etc / "settings-pin-site"),
                mock.patch.object(site.events, "event", lambda _: None),
            ):
                with mock.patch.object(site.files, "write", side_effect=OSError("the stick is gone")):
                    self.assertRaises(OSError, site.put, {"site.conf": b"BROKER=a\n"})
                self.assertTrue((etc / "settings-pin-site").exists())
                site.put({"site.conf": b"SETTINGS_PIN_SHA256=new\n"})
                self.assertTrue((etc / "settings-pin-site").exists())  # settings.pin migrate writes over it
                site.put({"site.conf": b"BROKER=a\n"})
                self.assertFalse((etc / "settings-pin-site").exists())

    def test_only_the_files_of_a_site_and_its_folder_of_certificates(self) -> None:
        def tar(*extra: tuple[str, bytes]) -> bytes:
            data = io.BytesIO()
            with tarfile.open(fileobj=data, mode="w") as out:
                for name, kind in ((site.MARK, tarfile.REGTYPE), ("ca", tarfile.DIRTYPE), *extra):
                    member = tarfile.TarInfo(name)
                    member.type = kind
                    out.addfile(member)
            return data.getvalue()

        self.assertEqual(list(site.unpack(tar(("site.conf", tarfile.REGTYPE))) or {}), ["site.conf"])
        for extra in (("elsewhere", tarfile.DIRTYPE), ("site.conf", tarfile.SYMTYPE)):
            with self.subTest(extra):
                self.assertIsNone(site.unpack(tar(extra)))


class Questions(unittest.TestCase):
    ONE = disks.Disk("/dev/sda", 8 * GIB, "Disk", False)
    TWO = disks.Disk("/dev/sdb", 8 * GIB, "Disk", False)

    def choose(
        self, found: list[disks.Disk], mode: str, typed: list[str], named: str = ""
    ) -> tuple[disks.Disk | None, int]:
        english = Path(__file__).parents[2] / "translations/en.txt"
        with mock.patch.object(texts.files, "read", lambda f: english.read_text(encoding="utf-8")):
            console = ui.Console(texts.Texts("en"))
        with mock.patch("builtins.input", side_effect=typed) as asked, redirect_stdout(io.StringIO()):
            return installer.choose(console, found, mode, named), asked.call_count

    def test_erasing_is_asked_and_no_is_the_default(self) -> None:
        self.assertEqual(self.choose([self.ONE], "disk", [""]), (None, 1))
        self.assertEqual(self.choose([self.ONE], "disk", ["1"]), (self.ONE, 1))
        self.assertEqual(self.choose([self.ONE], "alongside", ["1"]), (self.ONE, 1))

    def answers(self, typed: list[str], passwords: list[str]) -> tuple[dict[str, str], str]:
        english = Path(__file__).parents[2] / "translations/en.txt"
        with mock.patch.object(texts.files, "read", lambda f: english.read_text(encoding="utf-8")):
            console = ui.Console(texts.Texts("en"))
        with tempfile.TemporaryDirectory() as folder:
            zones = Path(folder) / "zones"
            (zones / "Europe").mkdir(parents=True)
            (zones / "Europe/Rome").write_text("TZif")
            for name in ("Europe/it", "Europe/us", "zone.tab", "tzdata.zi"):
                (zones / name).write_text("x")
            (Path(folder) / "outside").write_text("TZif")
            typed = [word.replace("OUTSIDE", f"{folder}/outside") for word in typed]
            with (
                mock.patch.object(installer.paths, "ZONES", zones),
                mock.patch.object(installer, "XKB", zones / "Europe"),
                mock.patch("builtins.input", side_effect=typed),
                mock.patch("getpass.getpass", side_effect=passwords),
                redirect_stdout(io.StringIO()) as screen,
            ):
                return installer.answers(console), screen.getvalue()

    def test_two_passwords_not_the_same_are_said(self) -> None:
        given, screen = self.answers(["it", "Europe/Rome"], ["one", "two", "three", "three"])
        self.assertEqual(given["password"], "three")
        self.assertIn("not the same", screen)

    def test_a_time_zone_is_a_name_of_a_zone_never_a_path_of_the_disk(self) -> None:
        given, _ = self.answers(["it", "OUTSIDE", "zone.tab", "tzdata.zi", "Europe/Rome"], ["", ""])
        self.assertEqual(given["zone"], "Europe/Rome")

    def test_a_keyboard_is_the_name_of_a_layout(self) -> None:
        given, _ = self.answers(["\u00e9", "itt", "it", "Europe/Rome"], ["", ""])
        self.assertEqual(given["keyboard"], "it")

    def test_a_figure_that_is_no_number_is_no_choice(self) -> None:
        with mock.patch("builtins.input", side_effect=["\u00b2", "1"]), redirect_stdout(io.StringIO()):
            self.assertEqual(ui.Console(mock.Mock()).choose("?", ["a"], cancel=False), 1)

    def test_the_prompt_is_on_the_screen(self) -> None:
        with mock.patch("builtins.input", return_value=" x "), redirect_stdout(io.StringIO()) as screen:
            self.assertEqual(ui.typed("> "), "x")
        self.assertEqual(screen.getvalue(), "> ")

    def test_unattended_asks_only_when_the_disk_is_not_certain(self) -> None:
        self.assertEqual(self.choose([self.ONE], "unattended", []), (self.ONE, 0))
        self.assertEqual(self.choose([self.ONE, self.TWO], "unattended", [], "/dev/sdb"), (self.TWO, 0))
        self.assertEqual(self.choose([self.ONE, self.TWO], "unattended", [""]), (None, 1))
        self.assertEqual(self.choose([self.ONE, self.TWO], "unattended", ["2", "1"]), (self.TWO, 2))

    def test_no_disk_and_a_name_that_is_not_there(self) -> None:
        for found, named, key in (([], "", "INST_NO_DISK"), ([self.ONE], "/dev/sdz", "INST_NAMED")):
            with self.assertRaises(layout.Refused) as why:
                self.choose(found, "unattended", [], named)
            self.assertEqual(why.exception.key, key)

    def test_the_language_of_the_build_unless_the_site_says_one(self) -> None:
        for of_site, locale, expected in (
            ({}, "it_IT.UTF-8", "it"),
            ({"LANGUAGE": "de"}, "it_IT.UTF-8", "de"),
            ({}, "zh_CN.UTF-8", "en"),
        ):
            with mock.patch.object(
                installer.conf.files,
                "old",
                lambda f, of_site=of_site: (
                    "".join(f"{k}={v}\n" for k, v in of_site.items()) if f == installer.paths.SITE else ""
                ),
            ):
                self.assertEqual(installer.language({"LOCALE": locale}), expected)

    def test_boot_parameters(self) -> None:
        cmdline = "boot=live otr.install=unattended otr.disk=/dev/sdb quiet"
        self.assertEqual(
            (
                installer.option(cmdline, "otr.install"),
                installer.option(cmdline, "otr.disk"),
                installer.option(cmdline, "x"),
            ),
            ("unattended", "/dev/sdb", ""),
        )


class BootLoader(unittest.TestCase):
    def calls(self, efi: bool, alongside: bool = False) -> list[str]:
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        info, pool = folder / "var/lib/dpkg/info", folder / "pool"
        for made in (info, pool, folder / "tmp"):
            made.mkdir(parents=True)
        for name in ("shim-signed.list", "grub-efi-amd64-bin:amd64.list", "grub-pc-bin.list"):
            (info / name).touch()
        for name in ("grub-pc_2_amd64.deb", "grub-efi-amd64_2_amd64.deb"):
            (pool / name).touch()
        said: list[str] = []

        def run(*command: object, **_: object) -> str:
            said.append(" ".join(str(word) for word in command))
            if command[0] == "cp":
                Path(str(command[2])).touch()
            return ""

        with (
            mock.patch.object(system, "TARGET", folder),
            mock.patch.object(system, "MEDIUM", folder),
            mock.patch.object(system, "run", run),
        ):
            system.boot_loader("/dev/sda", efi, alongside, "ROOT")
        return [c.partition("LC_ALL=C.UTF-8 ")[2] for c in said if c.startswith("chroot")]

    def test_the_one_of_the_firmware_and_the_other_kind_gone(self) -> None:
        bios, uefi = self.calls(False), self.calls(True)
        self.assertEqual(
            bios[0], "dpkg --purge --force-remove-protected --force-depends shim-signed grub-efi-amd64-bin"
        )
        self.assertIn("dpkg -i /tmp/grub-pc_2_amd64.deb", bios)
        self.assertIn("grub-install --target=i386-pc /dev/sda", bios)
        self.assertEqual(uefi[0], "dpkg --purge --force-remove-protected --force-depends grub-pc-bin")
        self.assertIn(
            "grub-install --target=x86_64-efi --efi-directory=/boot/efi --bootloader-id=debian --uefi-secure-boot"
            " --force-extra-removable",
            uefi,
        )
        self.assertFalse(any("removable" in call for call in self.calls(True, alongside=True)))  # Windows keeps its own
        self.assertEqual((bios[-1], uefi[-1]), ("apt-get check", "apt-get check"))

    def test_fstab(self) -> None:
        self.assertEqual(system.fstab("A", ""), "UUID=A / ext4 errors=remount-ro 0 1\n")
        self.assertIn("UUID=B /boot/efi vfat", system.fstab("A", "B"))


if __name__ == "__main__":
    unittest.main()
