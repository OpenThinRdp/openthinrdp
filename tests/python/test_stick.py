"""A live stick: its partition, its first copy, and what goes onto the disk of an installation from it."""

import contextlib
import os
import shutil
import stat
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from otr import conf, files
from otr.install import keep, stick

HERE = "4c4c4544-0042-3510-8051-b4c04f4a1234"
SHARED = keep.SHARED_UUID
MINE = keep.Machine(HERE, frozenset({"00:11:22:cc:dd:ee"}))


def says(table: dict[str, str], broken: str = "") -> object:
    """The programs that read: what each prints, by its name or its second word; BROKEN fails."""

    def run(*command: object, **_: object) -> "subprocess.CompletedProcess[str]":
        words = [str(word) for word in command]
        if words[0] == broken:
            return subprocess.CompletedProcess(words, 1, "", f"{broken}: broken")
        said = table.get(words[0], table.get(words[-1], table.get(words[1], "")))
        return subprocess.CompletedProcess(words, 0, said, "")

    return run


def put(root: Path, name: str, text: str = "x\n") -> None:
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text)


class Who(unittest.TestCase):
    def test_same_machine(self) -> None:
        card, other = "00:11:22:cc:dd:ee", "00:99:99:99:99:99"
        for name, here, there, same in (
            ("the same board", f"{HERE} {card}", f"{HERE} {other}", True),
            ("another board, same card", f"{HERE} {card}", f"11111111-2222-3333-4444-555555555555 {card}", False),
            ("a UUID every unit shares, the card decides", f"{SHARED} {card}", f"{SHARED} {card}", True),
            ("a shared UUID, no card in common", f"{SHARED} {card}", f"{SHARED} {other}", False),
            ("no UUID, a card in common", card, card, True),
            ("nothing written", f"{HERE} {card}", "", False),
            ("a UUID on one side only, a card in common", f"{HERE} {card}", card, True),
            (
                "a UUID of zeros tells nothing",
                f"{'0' * 8}-0000-0000-0000-{'0' * 12} {card}",
                f"{'0' * 8}-0000-0000-0000-{'0' * 12} {other}",
                False,
            ),
        ):
            with self.subTest(name):
                self.assertEqual(keep.Machine.parse(here).same(keep.Machine.parse(there)), same)

    def test_here(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            system = Path(folder)
            put(system, "class/dmi/id/product_uuid", HERE.upper() + "\n")
            put(system, "class/net/eth0/address", "AA:BB:CC:00:00:01\n")
            (system / "class/net/eth0/device").mkdir()
            put(system, "class/net/lo/address", "00:00:00:00:00:00\n")
            put(system, "class/net/wlan0/address", "\n")  # a card that says none
            (system / "class/net/wlan0/device").mkdir()
            self.assertEqual(keep.Machine.here(system).line(), f"{HERE} aa:bb:cc:00:00:01\n")

    def test_a_usb_adapter_moved_from_one_computer_to_another_tells_neither(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            system = Path(folder)
            for card, address, bus in (("eth0", "aa:00", "pci0000:00/0000:00:19.0"), ("eth1", "bb:00", "usb1/1-2")):
                put(system, f"class/net/{card}/address", address + "\n")
                (system / "devices" / bus).mkdir(parents=True)
                (system / f"class/net/{card}/device").symlink_to(system / "devices" / bus)
            self.assertEqual(keep.Machine.here(system).macs, {"aa:00"})
            (system / "class/net/eth0/device").unlink()
            self.assertEqual(keep.Machine.here(system).macs, {"bb:00"})  # nothing else to tell it by


class Brought(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.kept, self.root = Path(folder.name) / "rw", Path(folder.name) / "root"
        self.said: list[str] = []
        self.valid = True
        for target, name, value in (
            (keep.events, "event", self.said.append),
            (keep, "_valid", lambda _: self.valid),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        put(self.kept, keep.SETTINGS, "HOSTNAME=thin\nBROKER=rdp.example\n")
        for name in (
            "etc/openthinrdp/site.conf",
            "etc/openthinrdp/ca/site.crt",
            "etc/openthinrdp/sealed/wifi.conf.cred",
            "etc/wpa_supplicant/openthinrdp-wifi.conf",
            "var/lib/openthinrdp/lang",
            "var/lib/bluetooth/AA/info",
            "etc/ssh/ssh_host_ed25519_key",
            "etc/ssh/sshd_config",
            "var/lib/openthinrdp/network",
            "var/lib/openthinrdp/update-version",
            "var/lib/openthinrdp/x.lock",
        ):
            put(self.kept, name)
        (self.kept / "etc/ssh/ssh_host_ed25519_key").chmod(0o600)

    def bring(self, there: keep.Machine) -> set[str]:
        put(self.kept, keep.MACHINE_ID, there.line())
        keep.Import(self.kept, self.root, MINE).run()
        return self.there()

    def there(self) -> set[str]:
        return {path.relative_to(self.root).as_posix() for path in self.root.rglob("*") if path.is_file()}

    def test_a_file_that_cannot_be_brought_stops_no_other(self) -> None:
        (self.root / "etc/openthinrdp/site.conf").mkdir(parents=True)  # no file can take its place
        with self.assertRaisesRegex(OSError, "1 files of the live stick not brought"):
            self.bring(MINE)
        found = self.there()
        self.assertLessEqual({keep.SETTINGS, "var/lib/bluetooth/AA/info", "etc/ssh/ssh_host_ed25519_key"}, found)
        self.assertIn("etc/openthinrdp/site.conf of the live stick not brought", self.said[0])

    def test_the_same_machine(self) -> None:
        found = self.bring(MINE)
        self.assertEqual(
            found,
            {
                keep.SETTINGS,
                "etc/openthinrdp/site.conf",
                "etc/openthinrdp/ca/site.crt",
                "etc/openthinrdp/sealed/wifi.conf.cred",
                "etc/wpa_supplicant/openthinrdp-wifi.conf",
                "var/lib/openthinrdp/lang",
                "var/lib/bluetooth/AA/info",
                "etc/ssh/ssh_host_ed25519_key",
            },
        )
        self.assertEqual(stat.S_IMODE((self.root / "etc/ssh/ssh_host_ed25519_key").stat().st_mode), 0o600)
        self.assertIn("HOSTNAME=thin", (self.root / keep.SETTINGS).read_text())
        self.assertIn("set up live on this machine", self.said[-1])

    def test_another_machine(self) -> None:
        put(self.kept, keep.SSH_ALLOWED, 'ssh-ed25519 AAAAC3Nza admin@pc\ncommand="rm" ssh-rsa AAAA evil\nnot a key\n')
        (self.kept / "etc/openthinrdp/update-key.asc").symlink_to("/etc/hostname")
        found = self.bring(keep.Machine("", frozenset({"00:aa"})))
        self.assertEqual(
            found,
            {
                keep.SETTINGS,
                keep.SSH_ALLOWED,
                "etc/openthinrdp/site.conf",
                "etc/openthinrdp/ca/site.crt",
                "var/lib/openthinrdp/lang",
            },
        )
        self.assertEqual((self.root / keep.SETTINGS).read_text(), "BROKER=rdp.example\n")
        self.assertEqual((self.root / keep.SSH_ALLOWED).read_text(), "ssh-ed25519 AAAAC3Nza admin@pc\n")
        self.assertIn("set up live on another machine", self.said[-1])

    def test_settings_nobody_checked(self) -> None:
        self.valid = False
        with self.assertRaises(OSError):
            self.bring(keep.Machine("", frozenset()))
        self.assertNotIn(keep.SETTINGS, self.there())
        self.assertIn("installation: the settings of the live stick are not valid, not taken", self.said)

    def test_folders_and_files_keep_their_mode_and_owner(self) -> None:
        sealed = self.kept / "etc/openthinrdp/sealed"
        sealed.chmod(0o700)
        owner = 1234 if os.getuid() == 0 else os.getuid()
        for path in (sealed, sealed / "wifi.conf.cred"):
            os.chown(path, owner, -1)
        self.bring(MINE)
        there = self.root / "etc/openthinrdp/sealed"
        self.assertEqual(
            (stat.S_IMODE(there.stat().st_mode), there.stat().st_uid, (there / "wifi.conf.cred").stat().st_uid),
            (0o700, owner, owner),
        )

    def test_what_an_overlay_leaves_of_a_deleted_file_or_folder(self) -> None:
        brought = keep.Import(self.kept, self.root, MINE)
        for name in ("a/b/file", "gone"):
            put(self.root, name)
        device = mock.Mock(st_rdev=0)
        brought.delete(mock.Mock(st_rdev=os.makedev(1, 3)), self.root / "gone")  # a device of its own, not a deletion
        self.assertEqual(self.there(), {"a/b/file", "gone"})
        for name in ("a", "gone", "never-there"):
            brought.delete(device, self.root / name)
        self.assertEqual((os.listdir(self.root), brought.deleted), ([], 3))

    def test_deleted_in_the_live_system(self) -> None:
        # what the overlay leaves there, a character device 0/0, cannot be made in a container: lstat says it
        left = self.kept / "etc/openthinrdp/smb.cred"
        put(self.kept, "etc/openthinrdp/smb.cred")
        put(self.root, "etc/openthinrdp/smb.cred")
        real = Path.lstat

        def lstat(path: Path) -> object:
            return mock.Mock(st_mode=stat.S_IFCHR, st_rdev=0) if path == left else real(path)

        with mock.patch.object(Path, "lstat", lstat):
            self.assertNotIn("etc/openthinrdp/smb.cred", self.bring(MINE))
        self.assertIn("1 deleted there", self.said[-1])


class Stick(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.said: list[str] = []
        for target, name, value in (
            (stick.paths, "PERSIST", self.dir / "state"),
            (stick, "PARTITION", self.dir / "part"),
            (stick.events, "event", self.said.append),
            (stick.time, "sleep", lambda _: None),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_at_boot(self) -> None:
        settings = conf.Layers(())
        for name, persisted, setting, disk, state in (
            ("in use", True, "on", "/dev/sda", "on"),
            ("switched off", False, "off", "/dev/sda", "off"),
            ("no stick", False, "on", "", "not a live stick"),
            ("made now", False, "on", "/dev/sda", "made"),
        ):
            settings.layers = [{"LIVE_PERSISTENCE": setting}]
            with (
                self.subTest(name),
                mock.patch.object(stick, "ROOT", self.dir),
                mock.patch.object(stick.device, "on_stick", lambda: True),
                mock.patch.object(stick.device, "persisted", lambda persisted=persisted: persisted),
                mock.patch.object(stick, "stick_disk", lambda disk=disk: disk),
                mock.patch.object(stick, "make", lambda _: "made"),
            ):
                (self.dir / "var/lib/openthinrdp").mkdir(parents=True, exist_ok=True)
                stick.at_boot(settings)
                self.assertEqual((self.dir / "state").read_text(), f"{state}\n")
                self.assertEqual((self.dir / keep.MACHINE_ID).read_text(), keep.Machine.here().line())

    def test_the_disk_of_the_stick(self) -> None:
        for name, source, parent, transport, found in (
            ("a partition of a USB disk", "/dev/sda1", "sda", "usb", "/dev/sda"),
            ("an internal disk", "/dev/sda1", "sda", "sata", ""),
            ("mounted whole", "/dev/sda", "", "usb", ""),
            ("Ventoy or a CD", "/dev/mapper/ventoy", "", "usb", ""),
        ):
            said = {"findmnt": source, "-no": parent, "-dno": transport}
            run = lambda *c, said=said: subprocess.CompletedProcess(c, 0, said.get(c[0], said.get(c[1], "")), "")
            with self.subTest(name), mock.patch.object(stick.shell, "run", run):
                self.assertEqual(stick.stick_disk(), found)

    def test_no_room(self) -> None:
        with (
            mock.patch.object(stick.shell, "run", says({"blockdev": "1000000"})),
            mock.patch.object(stick.system, "table", lambda _: {"partitions": [{"start": 64, "size": 998937}]}),
            mock.patch.object(stick.shell, "succeeds", lambda *_: self.fail("nothing is written")),
        ):
            self.assertEqual(stick.make("/dev/sda"), "no room")

    def test_an_append_that_made_nothing_formats_nothing(self) -> None:
        image = [{"node": "/dev/sda1", "type": "cd", "start": 64, "size": 1000}]
        with (
            mock.patch.object(stick, "partitions", lambda _: image),
            mock.patch.object(stick.shell, "run", says({"blockdev": "100000000"})),
            mock.patch.object(stick.shell, "succeeds", lambda *c, **_: self.fail(f"written: {c}")),
            mock.patch.object(stick.subprocess, "run", lambda *c, **_: subprocess.CompletedProcess(c, 1)),
        ):
            self.assertEqual(stick.make("/dev/sda"), "no room")
        self.assertIn("could not be made", self.said[-1])

    def test_the_settings_partition_is_the_one_of_this_stick(self) -> None:
        said = {"blkid": "/dev/sdb3\n/dev/sda3\n", "/dev/sdb3": "sdb\n", "/dev/sda3": "sda\n"}
        with mock.patch.object(stick.shell, "run", says(said)):
            self.assertEqual(stick.settings_partition("/dev/sda"), "/dev/sda3")

    def test_what_cannot_be_read_is_not_an_empty_stick(self) -> None:
        said = {"findmnt": "/dev/sda1\n", "-no": "sda\n", "-dno": "usb\n", "blockdev": "100000000"}
        for broken in ("findmnt", "lsblk", "blkid", "blockdev"):
            with (
                self.subTest(broken),
                mock.patch.object(stick, "ROOT", self.dir),
                mock.patch.object(stick.device, "on_stick", lambda: True),
                mock.patch.object(stick.device, "persisted", lambda: False),
                mock.patch.object(stick, "partitions", lambda _: [{"node": "/dev/sda1", "start": 64, "size": 1000}]),
                mock.patch.object(stick.shell, "run", says(said, broken)),
                mock.patch.object(stick.shell, "succeeds", lambda *c, **_: self.fail(f"written: {c}")),
                mock.patch.object(stick, "add_partition", lambda *_: self.fail("written")),
            ):
                (self.dir / "var/lib/openthinrdp").mkdir(parents=True, exist_ok=True)
                stick.at_boot(conf.Layers(()))
                self.assertEqual((self.dir / "state").read_text(), "no room\n")
                self.assertIn(f"{broken}: broken", self.said[-1])

    def test_a_first_copy_that_will_not_happen_is_said(self) -> None:
        with (
            mock.patch.object(stick, "settings_partition", lambda _: ""),
            mock.patch.object(stick, "cut_short", lambda _: "/dev/sda3"),
            mock.patch.object(stick, "usable", lambda _: True),
            mock.patch.object(stick.shell, "run", says({"blockdev": "4000000"})),
            mock.patch.object(stick.shell, "succeeds", lambda *c, **_: c[0] != "systemd-run"),
        ):
            self.assertEqual(stick.make("/dev/sda"), "not copied")
        self.assertIn("will not be copied", self.said[-1])

    def test_a_partition_that_stays_mounted_is_not_emptied(self) -> None:
        def mount(*command: object, **_: object) -> bool:
            if command[0] == "mount":
                put(Path(str(command[-1])), "persistence.conf")
                return True
            return False  # umount

        with mock.patch.object(stick.shell, "succeeds", mount):
            with stick.mounted("/dev/sda3") as folder:
                assert folder
            self.addCleanup(shutil.rmtree, folder)
        self.assertTrue((folder / "persistence.conf").is_file())

    def test_a_stick_whose_settings_cannot_be_read_at_the_installation(self) -> None:
        with (
            mock.patch.object(stick.Path, "is_block_device", lambda _: True),
            mock.patch.object(stick, "disk_of", lambda _: "/dev/sdb"),
            mock.patch.object(stick, "settings_partition", lambda _: "/dev/sdb3"),
            mock.patch.object(stick, "mounted", lambda *_: contextlib.nullcontext(None)),
            self.assertRaisesRegex(OSError, "cannot be mounted"),
        ):
            stick.bring("/dev/sdb1")

    def test_a_partition_left_unfinished_is_finished(self) -> None:
        """Without persistence.conf the live system never uses it, and it was "made" for ever."""
        partition = self.dir / "mnt"
        partition.mkdir()
        inside = partition / "persistence.conf"
        for name, before, mounts, state, after in (
            ("never written", None, True, "made", "/ union\n"),
            ("cut while it was written", "", True, "made", "/ union\n"),
            ("whole", "/home\n", True, "made", "/home\n"),
            ("damaged", None, False, "no room", None),
        ):
            inside.unlink(missing_ok=True)
            if before is not None:
                inside.write_text(before)
            with (
                self.subTest(name),
                mock.patch.object(stick, "settings_partition", lambda _: "/dev/sda3"),
                mock.patch.object(stick, "mounted", lambda _, m=mounts: contextlib.nullcontext(m and partition)),
            ):
                self.said.clear()
                self.assertEqual(stick.make("/dev/sda"), state)
                self.assertEqual(files.read(inside), after)
                self.assertEqual(self.said, [] if mounts else ["live persistence: /dev/sda3 cannot be used"])

    def test_a_partition_cut_before_its_file_system_is_formatted_at_the_next_start(self) -> None:
        table = [{"node": "/dev/sda1", "type": "cd", "start": 64}, {"node": "/dev/sda3", "type": "83", "start": 9000}]
        ran: list[tuple[str, ...]] = []
        with (
            mock.patch.object(stick, "settings_partition", lambda _: ""),
            mock.patch.object(stick, "partitions", lambda _: table),
            mock.patch.object(stick.system, "blank", lambda part: part == "/dev/sda3"),
            mock.patch.object(stick.shell, "succeeds", lambda *c, **_: ran.append(c) or True),
            mock.patch.object(stick, "usable", lambda _: True),
            mock.patch.object(stick, "add_partition", lambda *_: self.fail("there is one already")),
        ):
            self.assertEqual(stick.make("/dev/sda"), "made")
        self.assertEqual((ran[0][0], ran[0][-1]), ("mkfs.ext4", "/dev/sda3"))

    def test_a_new_partition_that_cannot_be_used_is_not_said_to_keep(self) -> None:
        with (
            mock.patch.object(stick, "settings_partition", lambda _: ""),
            mock.patch.object(stick, "partitions", lambda _: []),
            mock.patch.object(stick, "image_end", lambda _: 10),
            mock.patch.object(stick.shell, "run", says({"blockdev": "100000000"})),
            mock.patch.object(stick.shell, "succeeds", lambda *_: True),
            mock.patch.object(stick, "add_partition", lambda *_: "/dev/sda3"),
            mock.patch.object(stick, "mounted", lambda _: contextlib.nullcontext(None)),
        ):
            self.assertEqual(stick.make("/dev/sda"), "no room")
        self.assertEqual(self.said, ["live persistence: /dev/sda3 cannot be used"])
        self.assertFalse((self.dir / "part").exists())

    @unittest.skipUnless(shutil.which("sfdisk"), "sfdisk")
    def test_a_partition_after_those_of_the_image(self) -> None:
        disk = str(self.dir / "sda")
        # as the images have it: the EFI partition inside the first one, which sfdisk itself would refuse to write
        table = b"".join(
            struct.pack("<B3xB3xII", 0, kind, start, size)
            for kind, start, size in ((0x17, 64, 1000000), (0xEF, 300, 5000))
        )
        with open(disk, "wb") as file:
            file.write(bytes(446) + table + bytes(32) + b"\x55\xaa")
            file.truncate(3 << 30)
        with (
            mock.patch.object(stick.system, "LOG", self.dir / "log"),
            mock.patch.object(stick.shell, "succeeds"),
            mock.patch.object(stick.Path, "is_block_device", lambda _: True),
        ):
            end = stick.image_end(disk)
            self.assertEqual(end, 1000063)
            self.assertEqual(stick.add_partition(disk, end), f"{disk}3")
            self.assertGreater(stick.image_end(disk), end + stick.SMALLEST)

    def test_status_waits_for_the_boot(self) -> None:
        def activating(*_: str) -> str:
            (self.dir / "state").write_text("no room\n")
            return "activating"

        with (
            mock.patch.object(stick.device, "persisted", lambda: False),
            mock.patch.object(stick.shell, "output", activating),
        ):
            self.assertEqual(stick.status(), "no room")

    def test_the_first_copy_without_plain_secrets(self) -> None:
        root, partition = self.dir / "root", self.dir / "mnt"
        partition.mkdir()
        for name in (
            "etc/openthinrdp/openthinrdp.conf",
            "etc/openthinrdp/smb.cred",
            "var/lib/openthinrdp/network",
            "var/lib/bluetooth/pairing",
        ):
            put(root, name)
        (self.dir / "part").write_text(f"{partition}\n")
        with (
            mock.patch.object(stick, "ROOT", root),
            mock.patch.object(stick, "mounted", lambda _: contextlib.nullcontext(partition)),
            mock.patch.object(stick.Path, "is_block_device", lambda _: True),
            mock.patch.object(stick.secret, "PLAIN", {"smb.cred": Path("/etc/openthinrdp/smb.cred")}),
        ):
            stick.seed()
        upper = partition / "rw"
        copied = {path.name for path in upper.rglob("*") if path.is_file()}
        self.assertEqual((copied, self.said), ({"openthinrdp.conf", "pairing"}, []))

    def test_another_stick_under_the_same_name_is_not_written(self) -> None:
        partition = self.dir / "mnt"
        (partition / "rw").mkdir(parents=True)
        put(partition, "rw/theirs")
        (self.dir / "part").write_text(f"{partition}\nUUID-OF-THIS-START\n")
        with (
            mock.patch.object(stick, "mounted", lambda _: contextlib.nullcontext(partition)),
            mock.patch.object(stick.Path, "is_block_device", lambda _: True),
            mock.patch.object(stick, "filesystem", lambda _: "UUID-OF-ANOTHER"),
        ):
            stick.seed()
        self.assertTrue((partition / "rw/theirs").exists())
        self.assertIn("is not the partition made at this start", self.said[0])

    def test_a_first_copy_cut_short_is_no_part_of_the_next_start(self) -> None:
        root, partition = self.dir / "root", self.dir / "mnt"
        partition.mkdir()
        put(root, "etc/hostname")
        put(root, "etc/hosts")
        (self.dir / "part").write_text(f"{partition}\n")
        run = stick.subprocess.run

        def cut(command: list[object], **more: object) -> object:
            if Path("etc/hosts") in command:
                raise KeyboardInterrupt
            return run(command, **more)

        with (
            mock.patch.object(stick, "ROOT", root),
            mock.patch.object(stick, "mounted", lambda _: contextlib.nullcontext(partition)),
            mock.patch.object(stick.Path, "is_block_device", lambda _: True),
            mock.patch.object(stick.subprocess, "run", cut),
            self.assertRaises(KeyboardInterrupt),
        ):
            stick.seed()
        self.assertFalse((partition / "rw").exists())

    def test_what_the_first_copy_left_out_is_said_on_the_stick(self) -> None:
        root, partition = self.dir / "root", self.dir / "mnt"
        partition.mkdir()
        events = root / "var/log/openthinrdp/events.log"
        put(root, "etc/hostname")
        put(root, "etc/hosts")
        put(root, "var/log/openthinrdp/events.log", "")
        (self.dir / "part").write_text(f"{partition}\n")
        run = stick.subprocess.run

        def full(command: list[object], **more: object) -> object:
            return run(["false"], check=False) if Path("etc/hosts") in command else run(command, **more)

        with (
            mock.patch.object(stick, "ROOT", root),
            mock.patch.object(stick, "mounted", lambda _: contextlib.nullcontext(partition)),
            mock.patch.object(stick.Path, "is_block_device", lambda _: True),
            mock.patch.object(stick.subprocess, "run", full),
            mock.patch.object(stick.events, "event", events.write_text),
        ):
            stick.seed()
        said = files.read(partition / "rw/var/log/openthinrdp/events.log")
        self.assertEqual(said, "live persistence: not copied onto the stick: etc/hosts")


if __name__ == "__main__":
    unittest.main()
