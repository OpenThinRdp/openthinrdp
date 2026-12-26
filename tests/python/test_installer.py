"""The installer from start to end on a machine whose commands are stood in for: what each mode writes on the disk, and
a command that fails is never an installation that happened."""

import io
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from otr import paths
from otr.install import __main__ as installer
from otr.install import disks, layout, system

GIB = 1024**3
NOT_OF_IT = ("stty", "systemctl", "umount")  # the console, the restart, and what a restart undoes by itself


class Machine:
    """One disk, its partition table in memory, and every command an installation runs."""

    def __init__(self, folder: Path) -> None:
        self.disk, self.target, self.medium = folder / "sda", folder / "target", folder / "medium"
        self.disk.write_bytes(b"\xeb" * 512)
        (self.medium / "live").mkdir(parents=True)
        (self.medium / "live/firmware.squashfs").touch()
        (self.medium / "pool").mkdir()
        for name in ("grub-pc_2_amd64.deb", "grub-efi-amd64_2_amd64.deb"):
            (self.medium / "pool" / name).touch()
        self.table: dict[str, Any] | None = None
        self.labels: dict[str, str] = {}  # of the partitions with a file system
        self.in_esp: dict[str, str] = {}  # the files of the EFI partition that was there
        self.ran: list[str] = []
        self.typed: dict[str, str] = {}  # the answers given to chroot's programs
        self.missing = ""  # what install.finish says it could not do
        self.fail_at, self.count, self.deaf = -1, 0, False

    def windows(self, label: str = "gpt") -> None:
        """An EFI partition and a system, 4 GiB each, on a 40 GiB disk."""
        kinds = [layout.ESP, "EBD0A0A2"] if label == "gpt" else ["7"]
        self.table, self.labels = self.empty(label), {}
        for number, kind in enumerate(kinds, 1):
            node, size = f"{self.disk}{number}", 4 * GIB // 512
            self.table["partitions"].append(
                {"node": node, "start": 2048 + (number - 1) * size, "size": size, "type": kind}
            )
            self.labels[node] = "Windows"

    @staticmethod
    def empty(label: str) -> dict[str, Any]:
        usable = {"firstlba": 2048, "lastlba": 40 * GIB // 512 - 34} if label == "gpt" else {}
        return {"label": label, "sectorsize": 512, **usable, "partitions": []}

    def uuid(self, node: str) -> str:
        return f"uuid-{node.removeprefix(str(self.disk))}"

    def __call__(self, command: Any, **more: Any) -> "subprocess.CompletedProcess[Any]":
        words = [str(word) for word in command]
        self.ran.append(" ".join(words))
        code, out, err = 0, "", ""
        if words[0] not in NOT_OF_IT:
            self.count += 1
        if words[0] not in NOT_OF_IT and self.count - 1 == self.fail_at:
            code, err = 1, f"{words[0]}: broken\n"
        else:
            done = getattr(self, words[0].replace(".", "_"), lambda *_: None)(words, more.get("input") or "")
            code, out, err = done if isinstance(done, tuple) else (0, done or "", "")
        if not more.get("text"):
            return subprocess.CompletedProcess(words, code, out.encode(), err.encode())
        return subprocess.CompletedProcess(words, code, out, err)

    def sfdisk(self, words: list[str], script: str) -> object:
        if "--json" in words:
            if self.table is None:
                return 1, "", f"sfdisk: {self.disk}: does not contain a recognized partition table\n"
            return json.dumps({"partitiontable": self.table})
        if "--delete" in words:
            assert self.table
            gone = f"{self.disk}{words[-1]}"
            self.table["partitions"] = [p for p in self.table["partitions"] if p["node"] != gone]
            self.labels.pop(gone, None)
        elif "--activate" not in words and not self.deaf:
            self.write(script.splitlines())
        return ""

    def write(self, lines: list[str]) -> None:
        if lines[0] == "label: gpt":
            self.table, self.labels, lines = self.empty("gpt"), {}, lines[1:]
        assert self.table
        for line in lines:
            said = dict(re.findall(r'(\w+)="?([^,"]+)', line))
            parts = self.table["partitions"]
            number = next(n for n in range(1, 9) if f"{self.disk}{n}" not in [p["node"] for p in parts])
            start = int(said.get("start", max((p["start"] + p["size"] for p in parts), default=2048)))
            parts.append({**said, "node": f"{self.disk}{number}", "start": start, "size": 2048})

    def blkid(self, words: list[str], _: str) -> object:
        part = words[-1]
        if words[1] == "-t":
            found = [node for node in self.labels if words[2] == f"UUID={self.uuid(node)}"]
            return found[0] if found else (2, "", "")
        if part not in self.labels:
            return 2, "", ""
        if "UUID" in words:
            return self.uuid(part)
        return self.labels[part] if "LABEL" in words else "some\n"

    def mkfs_vfat(self, words: list[str], _: str) -> None:
        self.labels[words[-1]] = "OTR-EFI"

    def mkfs_ext4(self, words: list[str], _: str) -> None:
        self.labels[words[-1]] = words[words.index("-L") + 1]

    def e2label(self, words: list[str], _: str) -> None:
        self.labels[words[1]] = words[2]

    def mount(self, words: list[str], _: str) -> None:
        if words[1:3] == ["-o", "ro"]:
            for name, text in self.in_esp.items():
                file = Path(words[-1]) / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(text)

    def umount(self, words: list[str], _: str) -> None:
        if (there := Path(words[-1]) / "EFI").is_dir() and words[1] != "-R":
            shutil.rmtree(there)

    def unsquashfs(self, *_: object) -> None:
        shutil.rmtree(self.target, ignore_errors=True)
        for folder in ("etc/default", "var/lib/openthinrdp", "var/lib/dpkg/info", "tmp", "boot"):
            (self.target / folder).mkdir(parents=True)
        (self.target / "etc/default/keyboard").write_text('XKBMODEL="pc105"\nXKBLAYOUT="us"\n')

    def cp(self, words: list[str], _: str) -> None:
        Path(words[2]).touch()

    def findmnt(self, *_: object) -> str:
        return "/dev/sdz1\n"

    def chroot(self, words: list[str], stdin: str) -> str:
        if stdin:
            self.typed[words[-1]] = stdin
        return self.missing if "install.finish" in words else ""


class Installed(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        self.folder, self.machine = folder, Machine(folder)
        self.mode, self.efi, self.answers = "disk", True, "1"
        zones = folder / "zones"
        (zones / "Europe").mkdir(parents=True)
        (zones / "Europe/Rome").write_text("TZif")
        (folder / "xkb").mkdir()
        (folder / "xkb/it").touch()
        found = disks.Disk(str(self.machine.disk), 40 * GIB, "Disk", False)
        fakes.patch_all(
            self,
            (
                (subprocess, "run", self.machine),
                (system, "TARGET", self.machine.target),
                (system, "MEDIUM", self.machine.medium),
                (system, "LOG", folder / "install.log"),
                (system, "BY", folder / "by"),
                (system, "_read_both_ends", lambda _: None),
                (paths, "ZONES", zones),
                (installer, "XKB", folder / "xkb"),
                (installer, "ANSWERS", folder / "install.conf"),
                (installer, "Texts", lambda _: fakes.Texts()),
                (installer, "option", lambda _, key: self.mode if key == "otr.install" else ""),
                (installer.disks, "used", lambda *_: set()),
                (installer.disks, "internal", lambda *_: [found]),
                (installer.hardware, "uefi", lambda: self.efi),
                (installer.time, "sleep", lambda _: None),
            ),
        )

    def install(self, *typed: str, passwords: tuple[str, ...] = ()) -> str:
        """The screen of one run of the installer; what is TYPED, then the first choice of everything."""
        said = iter(typed)
        with (
            mock.patch("builtins.input", lambda: next(said, self.answers)),
            mock.patch("getpass.getpass", side_effect=passwords),
            redirect_stdout(io.StringIO()) as screen,
        ):
            installer.main()
        return screen.getvalue()

    def written(self) -> list[str]:
        """The commands that changed the disk."""
        reads = ("sfdisk --json", "blkid", "findmnt", *NOT_OF_IT)
        return [line for line in self.machine.ran if not line.startswith(reads)]

    def roots(self) -> list[str]:
        return [node for node, label in self.machine.labels.items() if label == "otr-root"]

    def test_the_whole_disk(self) -> None:
        for self.efi, roles in ((True, [layout.ESP, layout.LINUX]), (False, [layout.BIOS_BOOT, layout.LINUX])):
            with self.subTest(efi=self.efi):
                self.machine.ran.clear()
                self.machine.windows()
                screen = self.install()
                self.assertIn("INST_ERASE", screen)
                self.assertIn("INST_DONE", screen)
                assert self.machine.table
                self.assertEqual([p["type"] for p in self.machine.table["partitions"]], roles)
                self.assertEqual(self.machine.disk.read_bytes()[:440], bytes(440))  # the old boot code is gone
                options = "--wipe=always --wipe-partitions=always"
                self.assertIn(f"sfdisk {options} {self.machine.disk}", self.machine.ran)
                last = [f"e2label {self.machine.disk}2 otr-root", "sync"]
                self.assertEqual(self.written()[-3:], ["sync", *last])
                fstab = (self.machine.target / "etc/fstab").read_text()
                self.assertEqual(" /boot/efi vfat " in fstab, self.efi, fstab)
                activated = f"sfdisk --activate {self.machine.disk} 1" in self.machine.ran
                self.assertEqual(activated, not self.efi)

    def test_beside_another_system(self) -> None:
        self.mode = "alongside"
        self.machine.windows()
        before = self.machine.disk.read_bytes()
        screen = self.install()
        self.assertIn("INST_ALONGSIDE", screen)
        self.assertIn("INST_DONE", screen)
        self.assertEqual(self.machine.disk.read_bytes(), before)
        self.assertEqual([self.machine.labels[f"{self.machine.disk}{n}"] for n in (1, 2)], ["Windows", "Windows"])
        self.assertEqual(self.roots(), [f"{self.machine.disk}3"])
        self.assertIn(f"sfdisk --append --wipe-partitions=always {self.machine.disk}", self.machine.ran)
        self.assertFalse([line for line in self.written() if line.startswith(("mkfs.vfat", "sfdisk --wipe="))])
        self.assertTrue((self.machine.target / "var/lib/openthinrdp/.dualboot").exists())

    def test_beside_another_system_on_a_bios_its_table_is_not_touched(self) -> None:
        self.mode, self.efi = "alongside", False
        self.machine.windows()
        assert self.machine.table
        del self.machine.table["partitions"][0]  # no EFI partition: that system starts from the BIOS
        self.assertIn("INST_DONE", self.install())
        self.assertIn(layout.BIOS_BOOT, [p["type"] for p in self.machine.table["partitions"]])
        self.assertFalse([line for line in self.machine.ran if "--activate" in line])

    def test_the_answer_is_no_and_nothing_is_written(self) -> None:
        self.machine.windows()
        screen = self.install("")
        self.assertIn("INST_CANCELLED", screen)
        self.assertEqual(self.written(), [])

    def test_what_the_person_answered_is_on_the_new_system(self) -> None:
        installer.ANSWERS.write_text("AUTO_INSTALL=no\n")
        screen = self.install("it", "Europe/Rome", passwords=("secret", "secret"))
        self.assertIn("INST_DONE", screen)
        etc = self.machine.target / "etc"
        self.assertEqual((etc / "default/keyboard").read_text(), 'XKBMODEL="pc105"\nXKBLAYOUT="it"\n')
        self.assertEqual((etc / "timezone").read_text(), "Europe/Rome\n")
        self.assertIn(f"ln -sfn {paths.ZONES}/Europe/Rome {etc / 'localtime'}", self.machine.ran)
        self.assertEqual(self.machine.typed["chpasswd"], "otradmin:secret\n")

    def test_no_command_that_fails_is_an_installation(self) -> None:
        """Every command in turn: never said installed, no disk said whole before its last step, and the next try
        installs."""
        for self.mode, self.efi in (("disk", True), ("disk", False), ("alongside", True)):
            self.machine.windows()
            self.machine.fail_at = -1
            self.machine.count = 0
            self.assertIn("INST_DONE", self.install())
            for failing in range(self.machine.count):
                with self.subTest(self.mode, efi=self.efi, failing=failing):
                    self.machine.windows()
                    self.machine.ran.clear()
                    self.machine.fail_at, self.machine.count = failing, 0
                    screen = self.install()
                    command = [line for line in self.machine.ran if line.split()[0] not in NOT_OF_IT][failing]
                    self.assertNotIn("INST_DONE", screen, command)
                    self.assertIn("INST_FAILED", screen, command)
                    whole = self.roots()
                    self.machine.fail_at = -1
                    again = self.install()
                    if whole:  # only the last sync was left: the system on the disk is complete
                        self.assertTrue(command == "sync" and "e2label" in " ".join(self.machine.ran), command)
                    else:
                        self.assertIn("INST_DONE", again, command)

    def test_partitions_that_were_not_made(self) -> None:
        """sfdisk says yes and the table stays: nothing is formatted."""
        self.machine.windows()
        self.mode, self.machine.deaf = "alongside", True
        self.assertIn("INST_FAILED", self.install())
        self.assertFalse([line for line in self.written() if line.startswith("mkfs")])

    def test_a_disk_that_cannot_be_read_is_not_an_empty_one(self) -> None:
        self.assertEqual(system.table(str(self.machine.disk)), {})  # no table on it
        self.machine.fail_at, self.machine.count = 0, 0
        with self.assertRaises(system.Failed):
            system.table(str(self.machine.disk))

    def test_the_debian_of_another_system_is_never_written_over(self) -> None:
        theirs = "search.fs_uuid uuid-2 root hd0,gpt2\n"
        mark = "EFI/debian/openthinrdp"
        for name, files, label, installs in (
            ("no EFI/debian", {"EFI/Microsoft/boot.efi": "x"}, "Debian", True),
            ("another Debian", {"EFI/debian/grub.cfg": theirs}, "Debian", False),
            ("one that cannot be told", {"EFI/debian/shimx64.efi": "x"}, "Debian", False),
            ("another one after ours", {"EFI/debian/grub.cfg": theirs, mark: "uuid-9\n"}, "Debian", False),
            ("one of ours, by its mark", {"EFI/debian/grub.cfg": theirs, mark: "uuid-9\nuuid-2\n"}, "x", True),
            ("ours of before the mark", {"EFI/debian/grub.cfg": theirs}, "otr-root", True),
            ("ours cut short", {"EFI/debian/grub.cfg": theirs}, system.UNFINISHED, True),
            ("ours cut before grub.cfg", {mark: "uuid-7\n"}, "Debian", True),
        ):
            with self.subTest(name):
                self.mode, self.machine.in_esp = "alongside", files
                self.machine.windows()
                self.machine.labels[f"{self.machine.disk}2"] = label
                self.machine.ran.clear()
                screen = self.install()
                self.assertEqual(("INST_DONE" in screen, "INST_DEBIAN" in screen), (installs, not installs), screen)
                if not installs:
                    self.assertFalse([line for line in self.written() if not line.startswith("mount -o ro")])

    def test_an_efi_partition_we_made_whose_system_is_gone_is_ours(self) -> None:
        self.mode = "alongside"
        for label, installs in (("OTR-EFI", True), ("SYSTEM", False)):
            with self.subTest(label):
                self.machine.windows()
                self.machine.labels[f"{self.machine.disk}1"] = label
                self.machine.in_esp = {"EFI/debian/grub.cfg": "search.fs_uuid gone root\n"}
                self.assertEqual("INST_DONE" in self.install(), installs)

    def test_the_mark_of_our_grub_is_left_beside_it(self) -> None:
        self.machine.windows()
        self.assertIn("INST_DONE", self.install())
        root = f"{self.machine.disk}2"
        mark = self.machine.target / "boot/efi/EFI/debian/openthinrdp"
        self.assertEqual(mark.read_text(), f"{self.machine.uuid(root)}\n")

    def test_grub_is_told_the_disk_by_a_name_that_stays(self) -> None:
        self.efi = False
        self.assertEqual(system.stable_name(str(self.machine.disk)), str(self.machine.disk))
        for folder, name in (("by-path", "pci-1"), ("by-id", "wwn-9"), ("by-id", "ata-Disk_1")):
            (self.folder / "by" / folder).mkdir(parents=True, exist_ok=True)
            (self.folder / "by" / folder / name).symlink_to(self.machine.disk)
            self.machine.windows()
            self.install()
            said = self.machine.typed["debconf-set-selections"].split()[-1]
            self.assertEqual(said, str(self.folder / "by" / folder / name))

    def test_what_is_missing_is_said(self) -> None:
        self.machine.windows()
        self.machine.missing = "MISSING INST_PART_SITE INST_PART_PACKAGES\n"
        screen = self.install()
        self.assertIn("INST_MISSING INST_PART_SITE, INST_PART_PACKAGES", screen)
        self.assertIn("INST_DONE", screen)


if __name__ == "__main__":
    unittest.main()
