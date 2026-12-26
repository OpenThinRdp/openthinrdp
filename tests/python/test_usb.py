"""USB storage used here or by Windows, on a /sys made by hand and files in place of disks."""

import contextlib
import io
import json
import os
import pwd
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from fakes import Device
from otr import conf, files, hardware, paths, redirect, uevents, usb
from otr.refused import Refused
from otr.usb import disks, eject, mount, stick, touch

MIB = 1 << 20


class Plugged(Device):
    def setUp(self) -> None:
        super().setUp()
        self.sys, self.said, self.ran = self.folder / "sys", list[str](), list[str]()
        self.refused: set[str] = set()  # commands that fail
        for module in (mount, eject, stick):
            self.patch(module.events, "event", self.said.append)
        self.patch(hardware, "SYS", self.sys)
        self.patch(hardware, "PROC", self.folder)
        self.patch(mount.shell, "succeeds", self.succeeds)
        self.blocks: list[dict] = []  # what lsblk says
        self.patch(disks.shell, "output", self.lsblk)
        (self.folder / "mounts").write_text("")

    def lsblk(self, *_: str) -> str:
        return json.dumps({"blockdevices": self.blocks})

    def succeeds(self, *command: object, timeout: float | None = None) -> bool:
        line = " ".join(map(str, command))
        self.ran.append(line)
        return line not in self.refused

    def plug(self, port: str, ident: str, *interfaces: str, disk: str = "") -> Path:
        """INTERFACES: class/protocol. The hub port is a folder next to it, as in the kernel."""
        real = self.sys / "devices/pci0/usb1" / port
        real.mkdir(parents=True)
        for name, value in zip(("idVendor", "idProduct"), ident.split(":")):
            (real / name).write_text(f"{value}\n")
        (real / "bDeviceClass").write_text("00\n")
        for number, interface in enumerate(interfaces):
            folder = real / f"{port}:1.{number}"
            folder.mkdir()
            kind, _, protocol = interface.partition("/")
            (folder / "bInterfaceClass").write_text(f"{kind}\n")
            (folder / "bInterfaceProtocol").write_text(f"{protocol}\n")
        if disk:
            (real / f"host/block/{disk}/{disk}1").mkdir(parents=True)
            for name, folder in ((disk, "class/block"), (f"{disk}1", "class/block")):
                (self.sys / folder).mkdir(parents=True, exist_ok=True)
                (self.sys / folder / name).symlink_to(next(real.rglob(name)))
        switch = self.sys / f"devices/pci0/usb1/1-0:1.0/usb1-port{port[-1]}"
        switch.mkdir(parents=True)
        (switch / "disable").write_text("0\n")
        (real / "port").symlink_to(switch)
        listed = self.sys / "bus/usb/devices"
        listed.mkdir(parents=True, exist_ok=True)
        (listed / port).symlink_to(real)
        return switch / "disable"

    def layers(self, **given: str) -> conf.Layers:
        settings = conf.Layers(())
        settings.layers = [given]
        return settings


class Rule(Plugged):
    def test_what_is_a_drive_here(self) -> None:
        self.plug("1-1", "1234:0001", "08", disk="sda")
        self.plug("1-2", "1234:0002", "08", "08", disk="sdb")
        self.plug("1-3", "1234:0003", "08", "02", "0a", disk="sdc")
        self.plug("1-4", "1234:0004", "0b", "08", disk="sdd")
        (self.sys / "class/block/sde1").mkdir()
        stick_, reader, instrument, card = "sda1", "sdb1", "sdc1", "sdd1"
        everything = {stick_, reader, instrument, card}
        for settings, here in (
            ({"USB_MODE": "auto"}, {stick_, reader, card}),
            ({"USB_MODE": "disks"}, everything | {"sde1"}),
            ({"USB_MODE": "all"}, set()),
            ({"USB_MODE": "all", "USB_LOCAL": "1234:0003"}, {instrument}),
            ({"USB_MODE": "auto", "USB_REDIRECT": "1234:0001 1234:0002"}, {card}),
            # once: neither here nor in Windows
            ({"USB_MODE": "all", "USB_REDIRECT": "1234:0001", "USB_LOCAL": "1234:0001"}, {stick_}),
        ):
            with self.subTest(settings):
                given = self.layers(**settings)
                found = {n for n in (*everything, "sde1") if usb.stays(usb.device_of(n), given)}
                self.assertEqual(found, here)


class Mounts(Plugged):
    def setUp(self) -> None:
        super().setUp()
        self.tags = {"TYPE": "vfat", "LABEL": "STICK"}
        self.patch(mount, "tag", lambda node, name: self.tags[name])
        self.patch(mount, "MEDIA", f"{self.folder}/media/")
        self.patch(mount.paths, "KIOSK_USER", pwd.getpwuid(os.getuid()).pw_name)
        self.patch(mount, "LOCK", self.folder / "mount-lock")
        self.plug("1-1", "1234:0001", "08", disk="sdz")

    def mount(self, **settings: str) -> str:
        """The words after "systemd-mount --collect"."""
        self.ran.clear()
        mount.mount("sdz1", self.layers(**{"USB_MODE": "disks"} | settings))
        return self.ran[0].partition("--collect ")[2] if self.ran else ""

    def test_the_file_systems_of_sticks_and_never_a_program_from_them(self) -> None:
        safe, own = "nosuid,nodev,noexec", f"uid={os.getuid()},gid={os.getgid()},umask=022"
        for kind, options in (
            ("vfat", f"-t vfat -o {safe},{own},utf8,flush"),
            ("exfat", f"-t exfat -o {safe},{own},utf8,flush"),
            ("ntfs", f"-t ntfs3 -o {safe},{own}"),
            ("iso9660", f"-t iso9660 -o {safe},ro"),
        ):
            with self.subTest(kind):
                self.tags["TYPE"] = kind
                self.assertEqual(self.mount(), f"{options} /dev/sdz1 {self.folder}/media/STICK")
        for kind in ("ext4", "xfs"):
            self.tags["TYPE"] = kind
            self.assertEqual(self.mount(), "")
            self.assertIn(f"USB storage sdz1 ({kind}, STICK) not mounted: only FAT", self.said[-1])

    def test_a_label_never_leaves_the_folder(self) -> None:
        for label, name in (
            ("A.B-1", "A.B-1"),
            ("My stick ", "My_stick"),
            ("a/../b", "a_.._b"),
            ("..", "USB-sdz1"),
            (".hid", "USB-sdz1"),
            ("", "USB-sdz1"),
        ):
            with self.subTest(label):
                self.tags["LABEL"] = label
                self.assertTrue(self.mount().endswith(f"/media/{name}"))

    def test_a_mount_that_fails_is_not_said_as_done(self) -> None:
        options = f"nosuid,nodev,noexec,uid={os.getuid()},gid={os.getgid()},umask=022,utf8,flush"
        self.refused = {f"systemd-mount --collect -t vfat -o {options} /dev/sdz1 {self.folder}/media/STICK"}
        self.mount()
        self.assertIn("could not be mounted on", self.said[-1])
        self.assertNotIn(" mounted on", self.said[-1].replace("could not be mounted on", ""))

    def test_two_sticks_of_one_label_at_once_get_two_folders(self) -> None:
        self.plug("1-2", "1234:0002", "08", disk="sdy")
        mounts = self.folder / "mounts"

        # the first one is still mounting when the second asks for its turn: both at it at once
        second, asked, turn = threading.Event(), [], mount.files.locked

        def locked(*arguments: object) -> object:
            asked.append(1)
            if len(asked) == 2:
                second.set()
            return turn(*arguments)

        def slow(*command: object, timeout: float | None = None) -> bool:
            second.wait(2)
            with mounts.open("a") as f:
                f.write(f"{command[-2]} {command[-1]} vfat rw 0 0\n")
            return True

        self.patch(mount.shell, "succeeds", slow)
        self.patch(mount.files, "locked", locked)
        self.patch(usb, "MEDIA", f"{self.folder}/media/")  # where the second one looks
        settings = self.layers(USB_MODE="disks")
        both = [threading.Thread(target=mount.mount, args=(part, settings)) for part in ("sdz1", "sdy1")]
        for one in both:
            one.start()
        for one in both:
            one.join()
        self.assertEqual(len({line.split()[1] for line in mounts.read_text().splitlines()}), 2)

    def test_once_and_only_what_is_used_here(self) -> None:
        self.assertEqual(self.mount(USB_MODE="all"), "")
        self.assertEqual(self.mount(USB_REDIRECT="1234:0001"), "")
        (self.folder / "mounts").write_text("/dev/sdz1 /media/STICK vfat rw 0 0\n")
        self.assertEqual(self.mount(), "")

    def test_what_windows_gets_now_is_unmounted(self) -> None:
        self.plug("1-2", "1234:0002", "08", disk="sdy")
        (self.folder / "mounts").write_text(
            "/dev/sda1 /boot/efi vfat rw 0 0\n/dev/sda2 /media/internal ext4 rw 0 0\n"
            "/dev/sdz1 /media/passed vfat rw 0 0\n/dev/sdy1 /media/kept vfat rw 0 0\n/dev/sdz2 /mnt/other ext4 rw 0 0\n"
        )
        mount.unmount_passed(self.layers(USB_MODE="auto", USB_REDIRECT="1234:0001"))
        self.assertEqual(self.ran, ["systemd-mount --umount /media/passed"])


class Eject(Plugged):
    def test_only_a_stick_nobody_uses_is_switched_off(self) -> None:
        (self.folder / "mounts").write_text(
            "/dev/sda1 / ext4 rw 0 0\n/dev/sdb1 /media/ONE vfat rw 0 0\n"
            "/dev/sdc1 /media/TWO vfat rw 0 0\n/dev/sdc2 /media/THREE vfat rw 0 0\n/dev/sr0 /media/DISC udf ro 0 0\n"
        )
        switches = {disk: self.sys / f"block/{disk}/device/delete" for disk in ("sda", "sdb", "sdc")}
        for switch in switches.values():
            switch.parent.mkdir(parents=True)
            switch.write_text("")
        self.refused = {"umount /media/TWO"}
        with contextlib.redirect_stdout(io.StringIO()) as out:
            eject.main()
        self.assertEqual(out.getvalue(), "OK ONE\nBUSY TWO\nOK THREE\n")
        self.assertEqual({disk: s.read_text() for disk, s in switches.items()}, {"sda": "", "sdb": "1\n", "sdc": ""})
        self.assertLess(self.ran.index("sync -f /media/TWO"), self.ran.index("umount /media/TWO"))
        self.assertIn("USB storage sdc1 still in use (TWO): not removed", self.said)

    def test_disks_that_cannot_be_read_are_not_a_success(self) -> None:
        self.patch(eject.disks, "system_blocks", lambda: None)
        self.assertEqual(eject.main(), 1)  # the corner says "safe to remove" on 0


def block(name: str, *mounts: str, on: tuple = (), tran: str = "usb") -> dict:
    """One of lsblk: its mounts, and what is on it (partitions, LUKS, LVM)."""
    found = {"name": f"/dev/{name}", "type": "disk", "tran": tran, "size": 8 * MIB, "model": "x"}
    return found | {"mountpoints": list(mounts) or [None], "children": list(on)}


class SystemDisk(Plugged):
    """Every way to a disk: to Windows, mounted here, ejected, written as a stick. None takes the running system's."""

    def setUp(self) -> None:
        super().setUp()
        self.plug("1-1", "1234:0001", "08", disk="sda")
        self.plug("1-2", "1234:0002", "08", disk="sdb")
        self.switch = self.sys / "block/sda/device/delete"
        self.switch.parent.mkdir(parents=True)
        self.patch(mount, "tag", lambda node, name: {"TYPE": "vfat", "LABEL": "EFI"}[name])
        self.patch(mount.paths, "KIOSK_USER", pwd.getpwuid(os.getuid()).pw_name)
        self.patch(mount, "LOCK", self.folder / "lock")
        self.patch(mount, "MEDIA", f"{self.folder}/media/")

    def taken(self) -> tuple[bool, bool, bool, bool]:
        """Whether sda is: given to Windows, mounted here, switched off, offered to be written."""
        settings = self.layers(USB_MODE="all", USB_LOCAL="")
        plugged = redirect.read_usb()
        ids = redirect.usb_ids(plugged, "all", set(), redirect.kept_ids(plugged, set(), set(), set()))
        self.ran.clear()
        (self.folder / "mounts").write_text("")
        mount.mount("sda2", self.layers(USB_MODE="disks"))
        mounted = any(line.startswith("systemd-mount") for line in self.ran)
        self.switch.write_text("")
        (self.folder / "mounts").write_text("/dev/sda2 /media/EFI vfat rw 0 0\n")
        with contextlib.redirect_stdout(io.StringIO()):
            eject.main()
        try:
            written = "/dev/sda" in stick.writable(settings)
        except Refused:  # disks that cannot be read: none is offered
            written = False
        return "1234:0001" in ids, mounted, self.switch.read_text() == "1\n", written

    def test_wherever_the_system_is_on_it(self) -> None:
        root = block("luks", on=(block("vg-root", "/"),))
        system = {
            "a live stick": [block("sda1", "/run/live/medium"), block("sda2", "/media/EFI")],
            "installed on a USB disk": [block("sda1", "/boot/efi"), block("sda2", "/")],
            "/boot apart, the root in LUKS and LVM": [block("sda1", "/boot"), block("sda2", on=(root,))],
            "swap alone": [block("sda1", "[SWAP]"), block("sda2")],
        }
        for name, parts in system.items():
            with self.subTest(name):
                self.blocks = [block("sda", on=tuple(parts)), block("sdb")]
                self.assertEqual(self.taken(), (False, False, False, False))

    def test_a_disk_of_data_is_free(self) -> None:
        self.blocks = [block("nvme0n1", "/", tran="nvme"), block("sda", on=(block("sda2", "/media/EFI"),))]
        self.assertEqual(self.taken(), (True, True, True, True))

    def test_disks_that_cannot_be_read_are_all_the_systems(self) -> None:
        for said in ("", "lsblk: failed"):
            with self.subTest(said), mock.patch.object(disks.shell, "output", lambda *_, said=said: said):
                self.assertEqual(self.taken(), (False, False, False, False))
        self.assertIn("USB storage sda2 not mounted: the disks of the device cannot be read", self.said)
        self.assertIn("USB storage not removed: the disks of the device cannot be read", self.said)


class Touch(Plugged):
    def test_noted_once(self) -> None:
        self.patch(touch, "LOCK", self.folder / "lock")
        for ident in ("abcd:0001", "abcd:0002", "abcd:0001", "$(x):0001"):
            touch.note(ident)
        self.assertEqual(redirect.TOUCH_SEEN.read_text(), "abcd:0001\nabcd:0002\n")


class Changed(unittest.TestCase):
    def test_the_socket_of_the_kernel_is_closed_after_use(self) -> None:
        with uevents.Changes("usb") as changes:
            self.assertGreaterEqual(changes.kernel.fileno(), 0)
        self.assertEqual(changes.kernel.fileno(), -1)


class Used(unittest.TestCase):
    def test_run_without_a_partition_or_a_touch_screen(self) -> None:
        for program in (mount, touch):
            with self.subTest(program.__name__), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(program.main([]), 2)


class Waited(Plugged):
    def test_a_touch_screen_is_not_written_without_the_lock(self) -> None:
        @contextlib.contextmanager
        def taken(path: Path, wait: float):
            yield False

        self.patch(touch.files, "locked", taken)
        self.patch(touch.events, "event", self.said.append)
        touch.note("abcd:0001")
        self.assertFalse(redirect.TOUCH_SEEN.exists())
        self.assertIn("not noted", self.said[-1])


class Stick(Plugged):
    def setUp(self) -> None:
        super().setUp()
        self.mounted = {"sdb1": ["/media/DATA"], "sdc1": ["/run/live/medium"], "vg-root": ["/"], "sda1": ["/"]}
        for name, size in (("sda", 8), ("sdb", 8), ("sdc", 8), ("sdd", 1), ("sde", 8)):
            os.truncate(os.open(self.folder / name, os.O_CREAT | os.O_WRONLY), size * MIB)
        self.plug("1-1", "aaaa:bbbb", "08", disk="sdb")
        self.plug("1-2", "1234:5678", "08", disk="sdd")
        self.patch(stick, "LOCK", self.folder / "stick.lock")

    def part(self, name: str, *children: dict) -> dict:
        found = {"name": f"{self.folder}/{name}", "mountpoints": self.mounted.get(name, [None])}
        return found | ({"children": list(children)} if children else {})

    def lsblk(self, *_: str) -> str:
        def disk(name: str, tran: str, size: int, model: str, *children: dict, kind: str = "disk") -> dict:
            return self.part(name, *children) | {"tran": tran, "type": kind, "size": size, "model": model}

        found = [
            disk("sdb", "usb", 8 * MIB, "Ultra Fit  ", self.part("sdb1")),
            disk("sda", "sata", 8 * MIB, "SSD", self.part("sda1")),
            disk("sdc", "usb", 8 * MIB, "Live", self.part("sdc1")),
            disk("sdd", "usb", MIB, "Tiny"),
            disk("sde", "usb", 8 * MIB, "Lvm", self.part("sde3", self.part("vg-root"))),
            disk("sr0", "usb", MIB, "DVD", kind="rom"),
            disk("sdf", "usb", 0, "Empty reader"),
        ]
        return json.dumps({"blockdevices": found})

    def succeeds(self, *command: object, timeout: float | None = None) -> bool:
        if command[0] == "umount" and "umount" not in self.refused:
            self.mounted.pop(Path(str(command[1])).name, None)
        return super().succeeds(*command)

    def ask(self, *words: str, sent: bytes = b"") -> tuple[int, str]:
        arguments = [w if w.isdigit() or i != 1 else f"{self.folder}/{w}" for i, w in enumerate(words)]
        with (
            contextlib.redirect_stdout(io.StringIO()) as out,
            mock.patch.object(stick.sys, "stdin", mock.Mock(buffer=io.BytesIO(sent))),
        ):
            return stick.main(arguments), out.getvalue().replace(f"{self.folder}/", "")

    def test_the_disks_offered(self) -> None:
        both = "sdb\t8388608\tUltra Fit\nsdd\t1048576\tTiny\n"
        self.assertEqual(self.ask("list"), (0, both))
        self.settings(USB_REDIRECT="1234:5678")
        self.assertEqual(self.ask("list"), (0, "sdb\t8388608\tUltra Fit\n"))
        self.assertEqual(self.ask("write", "sdd", "512")[0], 3)
        self.settings(USB_REDIRECT="1234:5678", USB_LOCAL="1234:5678")
        self.assertEqual(self.ask("list"), (0, both))

    def test_a_list_with_commas_is_read_as_one_with_spaces(self) -> None:
        self.settings(USB_REDIRECT="1234:5678,9999:0000")
        self.assertEqual(self.ask("list"), (0, "sdb\t8388608\tUltra Fit\n"))

    def test_one_write_at_a_time(self) -> None:
        with files.locked(stick.LOCK, 0):
            self.assertEqual(self.ask("write", "sdb", "512"), (6, "ERROR=another stick is being written\n"))

    def test_a_block_written_short_is_not_said_written(self) -> None:
        real = os.pwrite

        def short(disk: int, data: memoryview, where: int) -> int:
            return real(disk, data[:512], where)

        with mock.patch.object(stick.os, "pwrite", short):
            answer = self.ask("write", "sdb", str(MIB), sent=os.urandom(MIB + 512))
        self.assertEqual(answer, (5, "ERROR=writing sdb failed\n"))
        self.assertEqual((self.folder / "sdb").read_bytes()[:512], bytes(512))

    def test_written_and_read_back(self) -> None:
        for size in (MIB, 5 * MIB + 512):
            with self.subTest(size):
                body, table = os.urandom(size), os.urandom(512)
                self.assertEqual(self.ask("write", "sdb", str(size), sent=body + table), (0, "OK\n"))
                self.assertEqual((self.folder / "sdb").read_bytes()[: size + 512], table + body)
                digest = stick.hashlib.sha256(table + body).hexdigest()
                self.assertEqual(self.ask("sum", "sdb", str(size + 512)), (0, f"{digest}\n"))
        self.assertIn(f"{self.folder}/sdb (8388608 bytes) written by the manager", self.said[0])

    def test_refused(self) -> None:
        before = (self.folder / "sdb").read_bytes()
        for words, answer in (
            (("write", "sda", "512"), (3, "ERROR=sda is not a USB disk this device may write\n")),
            (("sum", "sdc", "512"), (3, "ERROR=sdc is not a USB disk this device may write\n")),
            (("write", "sdd", "1048576"), (4, "ERROR=the stick is too small\n")),
            (("write", "sdb", "1000"), (2, "ERROR=a size in sectors\n")),
            (("write", "sdb", "0"), (2, "ERROR=a size in sectors\n")),
            (("format",), (2, f"{stick.USAGE}\n")),
        ):
            with self.subTest(words):
                self.assertEqual(self.ask(*words), answer)
        self.refused = {"umount"}  # it says yes, and the partition is still mounted
        busy = (6, "ERROR=sdb is in use and cannot be unmounted\n")
        self.assertEqual(self.ask("write", "sdb", "512", sent=bytes(1024)), busy)
        self.assertEqual((self.folder / "sdb").read_bytes(), before)

    def test_an_input_that_stops_early_leaves_no_table(self) -> None:
        (self.folder / "sdb").write_bytes(b"\xff" * 8 * MIB)
        short = (5, f"ERROR=only 1000 of {MIB} bytes arrived for sdb\n")
        self.assertEqual(self.ask("write", "sdb", str(MIB), sent=os.urandom(1000)), short)
        self.assertEqual(self.ask("write", "sdb", str(MIB), sent=os.urandom(MIB + 100))[0], 5)
        self.assertEqual((self.folder / "sdb").read_bytes()[:512], bytes(512))


if __name__ == "__main__":
    unittest.main()
