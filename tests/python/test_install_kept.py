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

from install_room import GIB
from otr import texts
from otr.install import __main__ as installer
from otr.install import disks, layout, site, system, ui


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
