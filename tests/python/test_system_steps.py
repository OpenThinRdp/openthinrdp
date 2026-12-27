"""The settings put on the system and the USB sticks: what is run, what is written, what is said."""

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from otr import apply, authorities, kerberos
from otr.usb import eject, mount, stick, touch
from recorder import settings


class Room(unittest.TestCase):
    def setUp(self) -> None:
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.done: list[str] = []
        self.events: list[str] = []
        self.values: dict[str, str] = {}
        self.patch((apply.events, "event", self.events.append))

    def patch(self, *replaced: tuple[object, str, object]) -> None:
        fakes.patch_all(self, replaced)

    def note(self, *words: object) -> bool:
        self.done.append(" ".join(str(word) for word in words))
        return True

    def run_of(self, now: bool = True, **values: str) -> apply.Run:
        return apply.Run(settings(values), now)


class Steps(Room):
    def setUp(self) -> None:
        super().setUp()
        self.patch(
            (apply, "ETC", self.room),
            (apply.shell, "done", self.note),
            (apply.shell, "apart", lambda *command: self.note(*command) and self.started),
            (apply, "want", lambda on, *units: self.note("want", on, *units)),
            (apply.mount, "unmount_passed", lambda _: self.note("unmount passed")),
        )
        self.started = True

    def test_the_steps_in_their_order(self) -> None:
        names = [step.__name__ for step in apply.STEPS]
        self.assertEqual(
            names,
            [
                "time_servers",
                "report_interval",
                "time_zone",
                "by_the_clock",
                "anonymous_data",
                "security_updates",
                "usb",
                "ssh",
                "kiosk_account",
                "certificates",
                "keyboard_layout",
                "network",
            ],
        )
        with self.assertRaises(AttributeError):
            apply.Run(settings({}), False).now = True  # type: ignore[misc]

    def test_the_report_timer(self) -> None:
        apply.report_interval(self.run_of())
        self.assertEqual(self.done, ["systemctl daemon-reload", "systemctl restart openthinrdp-report.timer"])
        self.done.clear()
        apply.report_interval(self.run_of())
        self.assertEqual(self.done, [])

    def test_the_id_goes_only_when_off(self) -> None:
        self.patch((apply.stats, "forget", lambda: self.note("forget")))
        apply.anonymous_data(self.run_of(ANON_STATS="errors"))
        self.assertEqual(self.done, [])
        apply.anonymous_data(self.run_of(ANON_STATS="off"))
        self.assertEqual(self.done, ["forget"])

    def test_no_updates_without_the_program_of_debian(self) -> None:
        self.patch((apply.shutil, "which", lambda _: None))
        apply.security_updates(self.run_of())
        self.assertEqual((self.done, list(self.room.iterdir())), ([], []))

    def test_the_usb_rules_word_for_word(self) -> None:
        keep = 'ENV{PCSCLITE_IGNORE}=""'
        ignore = 'ENV{PCSCLITE_IGNORE}="1"'
        readers = (
            f'SUBSYSTEM=="usb", ENV{{DEVTYPE}}=="usb_interface", ATTR{{bInterfaceClass}}=="0b", {keep}\n'
            f'SUBSYSTEM=="usb", ENV{{DEVTYPE}}=="usb_device", ENV{{ID_USB_INTERFACES}}=="*:0b*", {keep}\n'
        )
        head = "# written by OpenThinRDP (otr/apply.py) from USB_MODE and USB_REDIRECT: do not edit\n"
        everything = apply.usb_rules(settings({"USB_REDIRECT": "1a2b:3c4d"}))
        one = f'SUBSYSTEM=="usb", ATTRS{{idVendor}}=="1a2b", ATTRS{{idProduct}}=="3c4d", {ignore}\n'
        self.assertEqual(everything, f'{head}SUBSYSTEM=="usb", {ignore}\n{one}{readers}')
        self.assertEqual(apply.usb_rules(settings({"USB_MODE": "disks"})), head + readers)

    def test_new_rules_are_taken_up(self) -> None:
        apply.usb(self.run_of())
        self.assertEqual(
            self.done,
            [
                "udevadm control --reload",
                "udevadm trigger --subsystem-match=usb --action=change",
                "systemctl try-restart pcscd.service",
                "unmount passed",
            ],
        )
        self.done.clear()
        apply.usb(self.run_of())
        self.assertEqual(self.done, [])

    def test_ssh_only_with_a_key(self) -> None:
        self.patch((apply.paths, "ETC", self.room), (apply.vault, "host_keys", lambda create: False))
        for text, on in ((None, False), ("", False), ("k", True)):
            if text is not None:
                (self.room / "authorized_keys").write_text(text)
            self.done.clear()
            apply.ssh(self.run_of(SSH="on"))
            self.assertEqual(self.done[0], f"want {on} ssh", text)
        self.done.clear()
        apply.ssh(self.run_of())
        self.assertEqual(self.done, ["want False ssh"])

    def test_the_layout_of_the_keyboard(self) -> None:
        self.patch((apply.keyboard, "wanted", lambda _: "it"))
        apply.keyboard_layout(self.run_of())
        self.assertEqual(self.done, ["setupcon -k --force"])
        self.assertIn('XKBLAYOUT="it"', (self.room / "default/keyboard").read_text())

    def test_the_network_then_the_vpn_apart(self) -> None:
        switched = [True]
        self.patch(
            (apply.network_apply, "apply", lambda _: self.note("network")),
            (apply.network_apply, "switched", lambda: switched[0]),
            (apply.os, "getpid", lambda: 7),
        )
        apply.network(self.run_of(NETMODE="static"))
        vpn = f"openthinrdp-vpn-apply-7 {apply.paths.HOME / 'run'} net.vpn apply"
        self.assertEqual(self.done, ["network", f"want True {apply.network_apply.CABLE}", vpn])
        self.assertEqual(self.events, [])
        for mode, on in (("dhcp", True), ("static", False)):
            switched[0], self.started = on, False
            self.done.clear()
            apply.network(self.run_of(NETMODE=mode))
            self.assertEqual(self.done[1], f"want False {apply.network_apply.CABLE}")
        self.assertEqual(self.events[-1], "apply: the VPN could not be started")

    def run_main(self, *arguments: str) -> tuple[int, list[Any]]:
        ran: list[Any] = []
        with (
            mock.patch.object(apply.device, "APPLY_LOCK", self.room / "lock"),
            mock.patch.object(apply.device, "APPLYING", self.room / "applying"),
            mock.patch.object(apply.pin, "migrate", lambda: ran.append("pin")),
            mock.patch.object(apply.conf, "for_a_program", lambda: self.read),
            mock.patch.object(apply.steps, "each", lambda what, steps, run: ran.append((what, run.now))),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            return apply.main(list(arguments)), ran

    def test_at_the_start_or_after_a_change(self) -> None:
        self.read = settings({})
        for arguments, now in (([], False), (["boot"], False), (["now"], True)):
            self.assertEqual(self.run_main(*arguments), (0, ["pin", ("apply", now)]))
        self.assertEqual(self.run_main("x"), (2, []))
        self.read = None
        self.assertEqual(self.run_main(), (1, ["pin"]))

    def test_one_at_a_time_waited_five_minutes(self) -> None:
        asked: list[float] = []

        @contextlib.contextmanager
        def locked(_: Path, wait: float):
            asked.append(wait)
            yield False

        self.patch((apply.files, "locked", locked))
        self.assertEqual(self.run_main(), (1, []))
        self.assertEqual(asked, [300])


class Trust(Room):
    def test_a_half_copy_of_before_is_cleared(self) -> None:
        ours, store = self.room / "ca", self.room / "store/openthinrdp"
        ours.mkdir()
        (ours / "a.crt").write_text("a")
        stale = store.with_name("openthinrdp.new")
        stale.mkdir(parents=True)
        (stale / "old.crt").write_text("x")
        self.patch(
            (authorities, "OURS", ours),
            (authorities, "STORE", store),
            (authorities.paths, "STATE", self.room),
            (authorities.shell, "succeeds", self.note),
        )
        authorities.install()
        self.assertEqual([f.name for f in store.iterdir()], ["a.crt"])

    def test_the_configuration_of_the_certificate_sign_in(self) -> None:
        self.assertEqual(
            kerberos._krb_conf("EX.TEST", "EX", ["dc1", "dc2"], Path("/a")),
            "[libdefaults]\n default_realm = EX.TEST\n dns_lookup_kdc = true\n canonicalize = true\n"
            " forwardable = true\n pkinit_anchors = FILE:/a\n"
            " pkinit_kdc_hostname = dc1\n pkinit_kdc_hostname = dc2\n[realms]\n"
            " EX = {\n  kdc = dc1\n  kdc = dc2\n }\n",
        )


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

        @contextlib.contextmanager
        def locked(_: Path, wait: float):
            asked.append(wait)
            yield False

        self.patch((mount.files, "locked", locked))
        mount.mount("sda1", settings({}))
        self.assertEqual(asked, [90])

    def test_from_udev(self) -> None:
        mounted: list[str] = []
        self.patch((mount, "mount", lambda partition, _: mounted.append(partition)))
        read = [settings({})]
        self.patch((mount.conf, "for_a_program", lambda: read[0]))
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual([mount.main(["sda1"]), mount.main([]), mount.main(["a", "b"])], [0, 2, 2])
            read[0] = None
            self.assertEqual(mount.main(["sdb1"]), 1)
        self.assertEqual(mounted, ["sda1"])

    def test_a_touch_screen_noted(self) -> None:
        seen = self.room / "new/touch"
        self.patch((touch.redirect, "TOUCH_SEEN", seen), (touch, "LOCK", self.room / "lock"))
        asked: list[float] = []
        real = touch.files.locked

        def locked(path: Path, wait: float):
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
            mock.patch.object(stick.os, "close", lambda fd: (closed.append(fd), real(fd))),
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
            mock.patch.object(stick.os, "close", lambda fd: (closed.append(fd), real(fd))),
            mock.patch.object(stick.os, "O_DIRECT", 0),
        ):
            self.assertEqual(stick._copy(io.BytesIO(b"d" * 4096), str(node), 4096), 4096)
        self.assertEqual(len(closed), 1)


if __name__ == "__main__":
    unittest.main()
