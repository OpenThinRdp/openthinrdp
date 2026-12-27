"""The end of an installation: the packages of the live system, the microcode, the initramfs once; and the files of the
organization on the stick."""

import io
import stat
import subprocess
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import ClassVar
from unittest import mock

import debs
import fakes
from otr import apt, boot_menu, device, events, initramfs, paths, secret, shell
from otr.install import finish, site, stick
from otr.settings import pin
from otr.updates import packages

INTEL, AMD = "processor : 0\nvendor_id : GenuineIntel\n", "processor : 0\nvendor_id : AuthenticAMD\n"


class Finish(debs.Mirror):
    def setUp(self) -> None:
        super().setUp()
        self.said: list[str] = []
        self.settings = self.folder / "initramfs-tools"
        self.settings.mkdir()
        (self.settings / "update-initramfs.conf").write_text("update_initramfs=yes\n")
        self.cpu = self.folder / "cpuinfo"
        self.rebuilt: list[str] = []
        for target, name, value in (
            (events, "event", self.said.append),
            (initramfs, "ETC", self.settings),
            (initramfs, "rebuild", lambda *options: self.rebuilt.append(f"{' '.join(options)} {self.held()}")),
            (boot_menu, "set_up", lambda: None),
            (finish, "CPU", self.cpu),
        ):
            self.replace(mock.patch.object(target, name, value))

    def held(self) -> str:
        return (self.settings / "update-initramfs.conf").read_text().strip()

    def finish(self, cpu: str, **packages: str) -> set[str]:
        """The packages there after the end of an installation; PACKAGES: a name and what it depends on."""
        names = {name.replace("_", "-"): needs for name, needs in packages.items()}
        if names:
            made = [self.deb(name, **({"Depends": needs} if needs else {})) for name, needs in names.items()]
            debs.dpkg("-i", *made)
        self.cpu.write_text(cpu)
        finish.main(finish.Medium(""))
        return set(apt.installed()) & set(names)

    def test_what_only_a_stick_needs_goes(self) -> None:
        left = self.finish(
            INTEL,
            live_boot="",
            live_config="",
            live_config_systemd="live-config",
            intel_microcode="",
            amd64_microcode="",
        )
        self.assertEqual(left, {"intel-microcode"})
        self.assertEqual(self.rebuilt, ["-k all update_initramfs=yes"])
        self.assertIn("installation: finished in ", self.said[-1])

    def test_nothing_that_others_need(self) -> None:
        left = self.finish(
            AMD, live_boot="", live_config="", otr_needs_live="live-config", intel_microcode="", amd64_microcode=""
        )
        self.assertEqual(left, {"live-boot", "live-config", "otr-needs-live", "amd64-microcode"})
        self.assertIn("installation: live_packages failed: apt would take otr-needs-live with them", self.said)

    def test_the_initramfs_is_not_made_for_each_package(self) -> None:
        during: list[str] = []
        self.replace(mock.patch.object(finish.apt, "remove", lambda *_: during.append(self.held())))
        self.finish(INTEL)
        self.assertEqual(during, ["update_initramfs=no # held by OpenThinRDP"] * 2)

    def test_the_site_before_the_settings_of_the_live_system(self) -> None:
        done: list[str] = []
        with (
            mock.patch.object(site, "bring", lambda cdrom: done.append(f"site {cdrom}")),
            mock.patch.object(stick, "bring", lambda cdrom: done.append(f"settings {cdrom}")),
            mock.patch.object(finish.from_stick, "install", lambda folder: done.append(f"firmware {folder}")),
        ):
            self.cpu.write_text("")
            finish.main(finish.Medium("/dev/sdb1", "/run/firmware"))
        self.assertEqual(done, [f"firmware {Path('/run/firmware')}", "site /dev/sdb1", "settings /dev/sdb1"])


class Failing(unittest.TestCase):
    """The end of an installation, its commands stood in for and one failing at a time."""

    # dpkg-query: its answer is read in otr/apt.py, where "nothing" and "no answer" are the same
    NOT_JUDGED = ("dpkg-query", "umount", "udevadm")

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.ran: list[str] = []
        self.fail_at = -1
        (self.dir / "disk").write_bytes(bytes(512))
        (self.dir / "grub").write_text("GRUB_DEFAULT=0\n")
        (self.dir / "quiet").write_text("quiet\n")
        (self.dir / "cpuinfo").write_text(INTEL)
        (self.dir / "update-initramfs.conf").write_text("update_initramfs=yes\n")
        fakes.patch_all(
            self,
            (
                (subprocess, "run", self.command),
                (events, "event", lambda _: None),
                (initramfs, "ETC", self.dir),
                (initramfs, "LOCK", self.dir / "lock"),
                (boot_menu, "SETTINGS", self.dir / "grub"),
                (boot_menu, "QUIET", self.dir / "quiet"),
                (boot_menu, "DONE", self.dir / "silent"),
                (boot_menu, "BESIDE", self.dir / "dualboot"),
                (finish, "CPU", self.dir / "cpuinfo"),
                (stick.system, "LOG", self.dir / "log"),
                (Path, "is_block_device", lambda _: True),
            ),
        )

    def command(self, command: list[object], **more: object) -> "subprocess.CompletedProcess[object]":
        words = [str(word) for word in command]
        counted = words[0] not in self.NOT_JUDGED
        failing = counted and len(self.counted()) == self.fail_at
        self.ran.append(" ".join(words))
        disk = str(self.dir / "disk")
        out = {
            "lsblk": "sdb\n" if "PKNAME" in words else f"{disk}\n",
            "blkid": "/dev/sdb3\n",
            "dpkg-query": "installed\tlive-boot\t1\ninstalled\tamd64-microcode\t1\n",
            "apt-get": "",
        }.get(words[0], "")
        out = out if more.get("text") else out.encode()  # type: ignore[assignment]
        err = f"{words[0]}: broken" if failing else ""
        return subprocess.CompletedProcess(words, int(failing), out, err if more.get("text") else err.encode())

    def counted(self) -> list[str]:
        return [line for line in self.ran if line.split()[0] not in self.NOT_JUDGED]

    def finished(self) -> str:
        """ "" when everything was done; else what is missing, or why the installation is not finished."""
        for mark in ("silent",):
            (self.dir / mark).unlink(missing_ok=True)
        self.ran.clear()
        with redirect_stdout(io.StringIO()) as said:
            try:
                finish.main(finish.Medium("/dev/sdb1"))
            except SystemExit as why:
                return f"not finished: {why}"
        return said.getvalue().removeprefix("MISSING").strip()

    def test_every_command_that_fails_is_known(self) -> None:
        with mock.patch.object(site, "partition", lambda _: None):
            self.assertEqual(self.finished(), "")
        commands = self.counted()
        for failing, command in enumerate(commands):
            if "noload" in command:  # not every file system takes it: the stick is mounted again without
                continue
            self.fail_at = failing
            with self.subTest(command), mock.patch.object(site, "partition", lambda _: None):
                self.assertNotEqual(self.finished(), "", command)

    def test_what_stops_an_installation_and_what_it_is_whole_without(self) -> None:
        for name, step, expected in (
            ("site", (site, "bring"), "INST_PART_SITE"),
            ("settings", (stick, "bring"), "INST_PART_SETTINGS"),
            ("packages", (finish.apt, "remove"), "INST_PART_PACKAGES"),
            ("menu", (boot_menu, "set_up"), "not finished: not done: menu"),
            ("initramfs", (initramfs, "rebuild"), "not finished: not done: whole_initramfs"),
        ):
            with (
                self.subTest(name),
                mock.patch.object(site, "partition", lambda _: None),
                mock.patch.object(*step, side_effect=OSError("broken")),
            ):
                self.assertEqual(self.finished(), expected)


class Debs(debs.Mirror):
    def test_those_of_this_device(self) -> None:
        for name, architecture, folders in (
            ("other", "arm64", ("debs", "debs/arm64")),
            ("everywhere", "all", ("debs",)),
            ("own", "amd64", ("debs", "debs/amd64")),
        ):
            made = self.deb(name, Architecture=architecture).read_bytes()
            for folder in folders:
                (self.folder / folder).mkdir(parents=True, exist_ok=True)
                (self.folder / folder / f"{Path(folder).name}-{name}.deb").write_bytes(made)
        for ours, found in (
            ("amd64", ["debs-everywhere.deb", "debs-own.deb", "amd64-own.deb"]),
            ("arm64", ["debs-everywhere.deb", "debs-other.deb", "arm64-other.deb"]),
        ):
            with mock.patch.object(device, "architecture", return_value=ours):
                self.assertEqual([deb.name for deb in packages.debs(self.folder)], found)


class Site(unittest.TestCase):
    FILES: ClassVar[dict[str, str]] = {
        "site.conf": "MGMT_SHARE=\\\\fs\\thin\r\n",
        "smb.cred": "username=svc\npassword=p\n",
        "update-key.asc": "key\n",
        "authorized_keys": "ssh-ed25519 AAAA admin\n",
        "ca/Site-CA.crt": "cert\n",
    }

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.etc = self.dir / "etc"
        self.said: list[str] = []
        fakes.patch_all(
            self,
            (
                (paths, "ETC", self.etc),
                (secret, "SEALED", self.etc / "sealed"),
                (secret, "MEMORY", self.dir / "secrets"),
                (secret, "PLAIN", {"smb.cred": self.etc / "smb.cred"}),
                (pin, "SITE", self.etc / "settings-pin-site"),
                (site, "TAKEN", self.dir / "site-stick"),
                (events, "event", self.said.append),
            ),
        )
        self.etc.mkdir()

    def tar(self, files: dict[str, str], mark: str = site.MARK, link: str = "") -> bytes:
        """As the manager writes it, with zeros up to the end of the partition."""
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            for name, text in {**({mark: "1\n"} if mark else {}), **files}.items():
                member = tarfile.TarInfo(name)
                member.size = len(text)
                tar.addfile(member, io.BytesIO(text.encode()))
            folder = tarfile.TarInfo("ca")
            folder.type = tarfile.DIRTYPE
            tar.addfile(folder)
            if link:
                member = tarfile.TarInfo(link)
                member.type, member.linkname = tarfile.SYMTYPE, "/etc/shadow"
                tar.addfile(member)
        return out.getvalue() + bytes(100_000)

    def there(self) -> set[str]:
        return {path.relative_to(self.etc).as_posix() for path in self.etc.rglob("*") if path.is_file()}

    def test_each_file_in_its_place(self) -> None:
        self.assertTrue(site.take(self.tar(self.FILES)))
        self.assertEqual(self.there(), set(self.FILES))
        self.assertEqual((self.etc / "site.conf").read_bytes(), self.FILES["site.conf"].encode())
        modes = {name: stat.S_IMODE((self.etc / name).stat().st_mode) for name in self.FILES}
        self.assertEqual(modes.pop("smb.cred"), 0o600)
        self.assertEqual(set(modes.values()), {0o644})  # sshd reads authorized_keys as the account that enters
        self.assertEqual(self.said, ["site: the settings of the site taken from the stick (5 files)"])

    def test_anything_else_on_it_and_nothing_is_taken(self) -> None:
        for name, data in (
            ("another name", self.tar({**self.FILES, "passwd": "x"})),
            ("out of the folder", self.tar({**self.FILES, "ca/../../shadow.crt": "x"})),
            ("a link with a good name", self.tar(self.FILES, link="ca/Evil.crt")),
            ("without the mark", self.tar(self.FILES, mark="")),
            ("no tar", b"x" * 5000),
            ("empty", bytes(5000)),
            ("larger than a partition", self.tar(self.FILES) + bytes(site.MOST)),
        ):
            with self.subTest(name):
                self.assertFalse(site.take(data))
                self.assertEqual(self.there(), set())
                self.assertIn("holds other files: nothing taken", self.said[-1])

    def test_what_the_new_files_replace(self) -> None:
        (self.etc / "sealed").mkdir()
        (self.etc / "sealed/smb.cred.cred").write_text("the password of before, in the TPM")
        (self.dir / "secrets").mkdir()
        (self.dir / "secrets/smb.cred").write_text("old")
        (self.etc / "smb.cred").symlink_to(self.dir / "secrets/smb.cred")
        pin.SITE.write_text("the PIN of the settings of before")
        self.assertTrue(site.take(self.tar(self.FILES)))
        self.assertEqual(self.there(), set(self.FILES))
        self.assertFalse((self.etc / "smb.cred").is_symlink())
        self.assertEqual((self.etc / "smb.cred").read_text(), self.FILES["smb.cred"])

    def test_at_the_start_only_when_the_stick_was_written_again(self) -> None:
        source = self.dir / "part"
        with (
            mock.patch.object(site, "_started_from", lambda: "/dev/sdb1"),
            mock.patch.object(site, "disk_of", lambda part: "/dev/sdb"),
            mock.patch.object(site, "partition", lambda disk: source),
            mock.patch.object(shell, "succeeds", lambda *_: True),
        ):
            for text, times in (("A=1\n", 1), ("A=1\n", 1), ("A=2\n", 2), ("A=2\n", 2)):
                source.write_bytes(self.tar({"site.conf": text}))
                site.main()
                self.assertEqual(len(self.said), times)

    def test_its_partition(self) -> None:
        disk = self.dir / "sdb"
        table = bytearray(512)
        table[446 + 4], table[446 + 32 + 4] = 0xEF, site.TYPE
        disk.write_bytes(table)
        parts = {number: self.dir / f"sdb{number}" for number in (1, 3)}
        names = "\n".join(map(str, [disk, *parts.values()]))
        with mock.patch.object(shell, "run", lambda *c, **_: subprocess.CompletedProcess(c, 0, names, "")):
            for content, found in ((self.tar(self.FILES), parts[3]), (b"another system", None)):
                for part in parts.values():
                    part.write_bytes(content)
                self.assertEqual(site.partition(str(disk)), found)

    def test_where_it_is_looked_for(self) -> None:
        for name, pi, live, source, found in (
            ("a live system", False, True, "/dev/sdb1", "/dev/sdb1"),
            ("the card of a Raspberry Pi", True, False, "/dev/mmcblk0p2", "/dev/mmcblk0p2"),
            ("Ventoy", False, True, "/dev/mapper/ventoy", ""),
            ("an installed PC", False, False, "/dev/sda2", ""),
        ):
            with (
                self.subTest(name),
                mock.patch.object(site, "PI", self.dir if pi else self.dir / "none"),
                mock.patch.object(device, "on_stick", lambda live=live: live),
                mock.patch.object(
                    shell, "run", lambda *c, source=source: subprocess.CompletedProcess(c, 0, f"{source}\n", "")
                ),
            ):
                self.assertEqual(site._started_from(), found)
