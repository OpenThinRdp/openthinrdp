"""USB storage used here or by Windows, on a /sys made by hand and files in place of disks."""

import contextlib
import io
import os
import pwd
import threading
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

from otr import redirect, uevents, usb
from otr.refused import Refused
from otr.usb import disks, eject, mount, stick, touch
from recorder import positional
from usb_room import Plugged, block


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
            return turn(*positional(arguments))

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
        def taken(path: Path, wait: float) -> Iterator[bool]:
            yield False

        self.patch(touch.files, "locked", taken)
        self.patch(touch.events, "event", self.said.append)
        touch.note("abcd:0001")
        self.assertFalse(redirect.TOUCH_SEEN.exists())
        self.assertIn("not noted", self.said[-1])


if __name__ == "__main__":
    unittest.main()
