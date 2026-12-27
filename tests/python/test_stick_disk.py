"""A live stick: its partition, its first copy, and what goes onto the disk of an installation from it."""

import contextlib
import shutil
import struct
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import places
from otr import conf, files
from otr.install import keep, stick
from stick_room import put, says


class Stick(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = places.folder_of(self)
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
