"""The settings put on the system and the USB sticks: what is run, what is written, what is said."""

import contextlib
import io
import os
import unittest
from contextlib import AbstractContextManager
from functools import partial
from pathlib import Path
from typing import Any
from unittest import mock

from otr.usb import eject, mount, stick, touch
from recorder import in_turn, never_free, settings, stand_in
from system_steps_room import Room


class Sticks(Room):
    def setUp(self) -> None:
        super().setUp()
        self.asked: list[tuple[str, object]] = []
        self.patch(
            (mount.events, "event", self.events.append),
            (mount.shell, "succeeds", self.succeeds),
        )

    def succeeds(self, *command: object, **how: object) -> bool:
        self.done.append(" ".join(map(str, command)))
        self.asked.append((self.done[-1], how.get("timeout")))
        return True

    def test_how_each_file_system_is_mounted(self) -> None:
        safe = "nosuid,nodev,noexec"
        own = "uid={uid},gid={gid},umask=022"
        self.assertEqual(
            mount.SYSTEMS,
            {
                "vfat": ("vfat", f"{safe},{own},utf8,flush"),
                "exfat": ("exfat", f"{safe},{own},utf8,flush"),
                "ntfs": ("ntfs3", f"{safe},{own}"),
                "ntfs3": ("ntfs3", f"{safe},{own}"),
                "iso9660": ("iso9660", f"{safe},ro"),
                "udf": ("udf", f"{safe},ro"),
            },
        )

    def test_a_blkid_that_does_not_answer_is_said(self) -> None:
        for code in (0, 2, mount.shell.NOT_RUN, mount.shell.TOO_LONG):
            ran = mock.Mock(returncode=code, stdout="vfat\n")
            with mock.patch.object(mount.shell, "run", return_value=ran):
                self.assertEqual(mount.tag(Path("/dev/sda1"), "TYPE"), "vfat")
        self.assertEqual(self.events, ["USB storage sda1: blkid did not answer, plug it in again"] * 2)

    def test_mounted_within_a_minute(self) -> None:
        where = f"{self.room}/media/"
        self.patch(
            (mount, "tag", lambda _, name: {"TYPE": "vfat", "LABEL": "L"}[name]),
            (mount, "stays", lambda *_: True),
            (mount.disks, "system_blocks", lambda: set()),
            (mount, "MEDIA", where),
            (mount, "mounted", list),
            (mount.pwd, "getpwnam", lambda _: mock.Mock(pw_uid=5, pw_gid=6)),
        )
        for _ in range(2):
            mount._mount("sdz9", settings({}))
        options = "nosuid,nodev,noexec,uid=5,gid=6,umask=022,utf8,flush"
        asked = f"systemd-mount --collect -t vfat -o {options} /dev/sdz9 {where}L"
        self.assertEqual(self.asked[0], (asked, 60))
        self.assertTrue(Path(f"{where}L").is_dir())

    def test_one_at_a_time_waited_longer_than_one_mount(self) -> None:
        asked: list[float] = []

        self.patch((mount.files, "locked", never_free(asked)))
        mount.mount("sda1", settings({}))
        self.assertEqual(asked, [90])

    def test_from_udev(self) -> None:
        mounted: list[str] = []
        self.patch((mount, "mount", lambda partition, _: mounted.append(partition)))
        read = [settings({})]
        self.patch((mount.conf, "for_a_program", lambda: read[0]))
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual([mount.main(["sda1"]), mount.main([]), mount.main(["a", "b"])], [0, 2, 2])
            read[0] = stand_in(None)
            self.assertEqual(mount.main(["sdb1"]), 1)
        self.assertEqual(mounted, ["sda1"])

    def test_a_touch_screen_noted(self) -> None:
        seen = self.room / "new/touch"
        self.patch((touch.redirect, "TOUCH_SEEN", seen), (touch, "LOCK", self.room / "lock"))
        asked: list[float] = []
        real = touch.files.locked

        def locked(path: Path, wait: float) -> AbstractContextManager[bool]:
            asked.append(wait)
            return real(path, wait)

        self.patch((touch.files, "locked", locked))
        for _ in range(2):
            self.assertEqual(touch.main(["1a2b:3c4d"]), 0)
        self.assertEqual((seen.read_text(), asked), ("1a2b:3c4d\n", [10, 10]))
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(touch.main([]), 2)

    def test_removed_safely(self) -> None:
        folder = self.room / "stick"
        folder.mkdir()
        self.patch((eject.shell, "succeeds", self.succeeds))
        self.assertTrue(eject.unmount(str(folder)))
        self.assertFalse(folder.exists())
        self.patch(
            (eject.disks, "system_blocks", lambda: set()),
            (eject, "mounted", lambda: [("sdz1", "/media/A")]),
            (eject, "unmount", lambda _: False),
            (eject.hardware, "SYS", self.room),
        )
        gone = self.room / "block/sdz/device/delete"
        gone.parent.mkdir(parents=True)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(eject.main(), 0)
        self.assertFalse(gone.exists())


class Written(Room):
    def disk(self, node: str, mounts: dict[str, list[str]] | None = None) -> Any:
        return mock.Mock(node=node, size=8 << 20, mounts=mounts or {})

    def test_only_the_parts_of_that_disk_are_unmounted(self) -> None:
        found = [self.disk("/dev/sdb", {"/dev/sdb1": ["/m"]}), self.disk("/dev/sdc", {"/dev/sdc1": ["/n"]})]
        self.patch((stick.disks, "read", lambda: found), (stick.shell, "succeeds", self.note))
        self.assertFalse(stick._unmount("/dev/sdb"))
        self.assertEqual(self.done, ["umount /dev/sdb1"])
        found[0].mounts = {}
        self.assertTrue(stick._unmount("/dev/sdb"))

    def test_the_steps_of_a_write(self) -> None:
        node = self.room / "disk"
        node.write_bytes(b"x" * 3 * stick.MIB)
        steps = self.done
        disk = mock.Mock(size=8 << 20)
        self.patch(
            (stick, "_checked", lambda *_: (disk, 1024)),
            (stick, "_unmount", lambda _: self.note("unmount")),
            (stick.shell, "succeeds", lambda *c: self.note(*c)),
            (stick, "_copy", lambda *_: self.note("copy") and 1024),
            (stick.events, "event", self.events.append),
        )
        table = b"t" * stick.SECTOR
        with mock.patch.object(stick.os, "fsync", lambda _: self.note("sync")):
            stick.write(str(node), "1024", io.BytesIO(table))
        reread = f"blockdev --rereadpt {node}"
        self.assertEqual(
            steps,
            ["unmount", "sync", reread, "copy", "sync", "udevadm settle", "unmount", reread],
        )
        self.assertEqual(node.read_bytes()[: stick.SECTOR], table)
        disk.size = 1024 + stick.SECTOR
        stick.write(str(node), "1024", io.BytesIO(table))
        disk.size = 1024 + stick.SECTOR - 1
        self.assertRaisesRegex(stick.Refused, "too small", stick.write, str(node), "1024", io.BytesIO(table))

    def test_read_back_from_the_stick_not_the_cache(self) -> None:
        node = self.room / "disk"
        node.write_bytes(b"a" * 8192)
        closed: list[int] = []
        real = os.close
        self.patch((stick, "_checked", lambda *_: (None, 4096)), (stick.shell, "succeeds", self.note))
        with (
            mock.patch.object(stick.os, "close", lambda fd: in_turn(partial(closed.append, fd), partial(real, fd))),
            mock.patch.object(stick.os, "O_DIRECT", 0),
        ):
            found = stick.checksum(str(node), "4096")
        self.assertEqual(found, stick.hashlib.sha256(b"a" * 4096).hexdigest())
        self.assertEqual((self.done, len(closed)), ([f"blockdev --flushbufs {node}"], 1))

    def test_the_copy_closes_the_stick(self) -> None:
        node = self.room / "disk"
        node.write_bytes(bytes(8192))
        closed: list[int] = []
        real = os.close
        with (
            mock.patch.object(stick.os, "close", lambda fd: in_turn(partial(closed.append, fd), partial(real, fd))),
            mock.patch.object(stick.os, "O_DIRECT", 0),
        ):
            self.assertEqual(stick._copy(io.BytesIO(b"d" * 4096), str(node), 4096), 4096)
        self.assertEqual(len(closed), 1)


if __name__ == "__main__":
    unittest.main()
