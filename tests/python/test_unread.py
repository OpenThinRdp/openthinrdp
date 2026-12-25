"""A file or a program that did not answer is not "empty" nor "all right": nothing is written over, deleted or said
done."""

import asyncio
import errno
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import fakes
from otr import asking, boot, conf, device, events, files, paths, scripts, shell, splash, stats
from otr.browser import __main__ as browser
from otr.firmware import by_hand, catalog, drivers, from_stick
from otr.kiosk import monitors
from otr.net import RECORD, migrate_device, switched, tunnel, vpn
from otr.remote_screen import __main__ as remote
from otr.report import parts, status
from otr.report import run as report
from otr.settings import central, folder, save
from otr.updates import notice, packages
from otr.usb import disks, stick, touch


class Unread(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name)
        fakes.patch_all(self, [(paths, "STATE", self.dir), (paths, "EVENTS", self.dir / "events")])

    def file(self, name: str, text: str) -> Path:
        made = self.dir / name
        made.write_text(text)
        return made

    def unreadable(self, *lost: Path) -> None:
        """These are there, and reading them fails."""
        read = Path.read_bytes

        def reading(path: Path) -> bytes:
            if path in lost:
                raise OSError(errno.EIO, "I/O error", str(path))
            return read(path)

        fakes.patch_all(self, [(Path, "read_bytes", reading)])

    def kept(self, file: Path, text: str, step: object) -> None:
        """STEP may fail, and FILE still holds TEXT."""
        self.unreadable(file)
        try:
            step()
        except OSError:
            pass
        with file.open() as f:
            self.assertEqual(f.read(), text)


class Settings(Unread):
    def test_the_settings_of_the_device_are_not_written_over(self) -> None:
        conf_file = self.file("conf", "BROKER=pc.example.test\n")
        fakes.patch_all(self, [(paths, "CONF", conf_file), (paths, "ETC", self.dir)])
        check = SimpleNamespace(settings=SimpleNamespace(keys=[], device={}), given={}, values={"SETTINGS_PIN": ""})
        say = SimpleNamespace(say=lambda *words: " ".join(words))
        with mock.patch.object(save.pin, "OWN", self.dir / "no-pin"):
            self.unreadable(conf_file)
            with self.assertRaises(save.Failed):
                save.store(check, say)
        with conf_file.open() as f:
            self.assertEqual(f.read(), "BROKER=pc.example.test\n")

    def test_changes_waiting_and_keys_of_the_folder_are_kept(self) -> None:
        files_ = (("local-pending.conf", "NTP=a\n"), ("central-managed", "NTP\n"), ("central-host.conf", "A=1"))
        for name, text in files_:
            with self.subTest(name):
                lost = self.file(name, text)
                made = object.__new__(folder.FolderRun)
                made.now, made.folder = "now", SimpleNamespace(copies={})
                with (
                    mock.patch.object(central, "PENDING", self.dir / "local-pending.conf"),
                    mock.patch.object(folder, "MANAGED", self.dir / "central-managed"),
                    mock.patch.object(folder, "NOT_APPLIED", self.dir / "none"),
                ):
                    self.kept(lost, text, lambda: self.assertIn("cannot be read", made._followed()))
                mock.patch.stopall()
                self.setUp()


class TheSettings(Unread):
    """A settings file that is there and cannot be read is not "every value as the project has it"."""

    def setUp(self) -> None:
        super().setUp()
        self.conf = self.file("openthinrdp.conf", "LANGUAGE=it\nANON_STATS=off\nVPN=wireguard\n")
        fakes.read_only_from(self, self.conf)
        fakes.patch_all(self, [(conf, "UNREAD", self.dir / "unread"), (conf.Layers, "good", None)])
        fakes.patch_all(self, [(conf.Layers, "lost", False)])
        self.done: list[object] = []

    def said(self) -> int:
        return sum("cannot be read" in line for line in events.read())

    def test_the_programs_of_root_change_nothing_and_say_it_once(self) -> None:
        fakes.patch_all(
            self,
            [
                (vpn, "ROOM", self.dir / "vpn"),
                (vpn, "check", self.done.append),
                (report, "attempt", lambda what, _: self.done.append(what)),
                (report.scripts, "start", lambda: self.done.append("script")),
                (browser.policy, "write", self.done.append),
                (browser.install, "start", self.done.append),
                (stats, "send", lambda *_: self.done.append("sent")),
                (stats, "forget", lambda: self.done.append("forgotten")),
            ],
        )
        self.unreadable(self.conf)
        programs = (
            ("VPN", lambda: vpn.main(["check"]), 1),
            ("report: folder, scripts of the site, updates", report.report, None),
            ("browser", lambda: browser.main([]), 1),
            ("statistics, off as far as anybody knows", lambda: stats.main([]), 1),
        )
        for name, program, code in programs:
            with self.subTest(name):
                self.assertEqual(program(), code)
        self.assertEqual((self.done, self.said()), ([], 1))

    def test_a_script_of_the_start_waits(self) -> None:
        fakes.patch_all(self, [(paths, "RUN", self.dir), (scripts, "launch", lambda *_: self.done.append(1))])
        self.unreadable(self.conf)
        with self.assertRaises(OSError):
            scripts.start()
        self.assertFalse((self.dir / scripts.STARTED).exists())

    def test_the_screen_that_is_up_keeps_the_last_ones(self) -> None:
        self.assertEqual(conf.Layers.now().get("LANGUAGE"), "it")
        self.unreadable(self.conf)
        self.assertEqual([conf.Layers.now().get("LANGUAGE") for _ in range(2)], ["it", "it"])
        self.assertEqual(self.said(), 1)


class AtTheStart(Unread):
    def test_the_old_folder_is_not_forgotten(self) -> None:
        old = self.file("old-share", "//server/share\n")
        fakes.patch_all(self, [(boot, "OLD_SHARE", old)])
        self.kept(old, "//server/share\n", boot.keep_old_share)

    def test_etc_environment_is_not_emptied(self) -> None:
        environment = self.file("environment", "PATH=/bin\n")
        fakes.patch_all(self, [(boot, "ENVIRONMENT", environment)])
        self.kept(environment, "PATH=/bin\n", boot.environment)

    def test_the_boot_picture_script_is_not_emptied(self) -> None:
        script = self.file(splash.SCRIPT, "draw();\n")
        picture = self.file("picture", "png")
        fakes.patch_all(self, [(splash, "THEME", self.dir), (splash, "_wanted", lambda: (picture, "0", "0"))])
        self.kept(script, "draw();\n", splash.write)


class Questions(unittest.TestCase):
    def test_a_window_that_crashed_is_not_a_no(self) -> None:
        fakes.patch_all(self, [(asking, "screen_on", lambda: True), (asking.shell, "code", lambda *_, **__: 1)])
        self.assertFalse(asking.cancelled(SimpleNamespace(show=lambda key: key), "heading", "text"))


class Network(Unread):
    def test_the_dns_to_put_back_is_kept(self) -> None:
        resolv = self.file("resolv.conf", f"{tunnel.OURS}\n")
        before = self.file("resolv.before", "nameserver 192.0.2.1\n")
        fakes.patch_all(self, [(tunnel, "RESOLV", resolv), (tunnel, "RESOLV_BEFORE", before)])
        self.kept(before, "nameserver 192.0.2.1\n", tunnel.dns_off)
        self.unreadable(resolv)
        with self.assertRaises(OSError):
            tunnel.dns_off()
        self.assertTrue(before.exists())

    def test_a_record_not_read_is_not_the_old_network(self) -> None:
        self.unreadable(RECORD)
        with self.assertRaises(OSError):
            switched()
        with self.assertRaises(OSError):
            migrate_device.Migrating.record(None)

    def test_interfaces_not_read_are_not_no_network(self) -> None:
        self.unreadable(Path("/etc/network/interfaces"))
        with self.assertRaises(OSError):
            migrate_device.Migrating.has_old(None)


class Updates(Unread):
    def test_no_list_of_packages_is_not_an_empty_one(self) -> None:
        fakes.patch_all(self, [(device, "architecture", lambda: "")])
        with self.assertRaises(OSError):
            packages._wanted(self.dir)

    def test_the_packages_missing_before_are_kept(self) -> None:
        missing = self.file("missing", "one\n")
        fakes.patch_all(self, [(packages.work, "MISSING", missing), (packages, "_log", lambda _: None)])
        self.kept(missing, "one\n", lambda: packages._miss(["two"], "why"))

    def test_the_security_notice_stays(self) -> None:
        kept, shown = self.file("kept", "id=n\n"), self.file("shown", "id=n\n")
        fakes.patch_all(self, [(notice, "KEPT", kept), (paths, "NOTICE", shown)])
        self.unreadable(kept)
        with self.assertRaises(OSError):
            notice._publish(fakes.layers())
        self.assertTrue(shown.exists())


class Usb(Unread):
    def test_disks_not_listed_are_not_unmounted(self) -> None:
        fakes.patch_all(self, [(disks, "read", lambda: None)])
        self.assertFalse(stick._unmount("/dev/sdz"))

    def test_the_touch_screens_noted_are_kept(self) -> None:
        seen = self.file("touch", "1111:2222\n")
        fakes.patch_all(self, [(touch.redirect, "TOUCH_SEEN", seen), (touch, "LOCK", self.dir / "lock")])
        self.kept(seen, "1111:2222\n", lambda: touch.note("3333:4444"))


class Folder(Unread):
    def test_the_keys_in_use_are_not_emptied(self) -> None:
        keys = self.file("authorized_keys", "ssh-ed25519 AAAA admin\n")
        image = self.file("authorized_keys.image", "ssh-ed25519 BBBB image\n")
        self.file("authorized_keys.central", "")
        fakes.patch_all(self, [(paths, "ETC", self.dir), (parts, "apply_keys", files.write)])
        trust = SimpleNamespace(
            share=SimpleNamespace(has=lambda _: False), gone_keep=lambda _: False, signed=True, fetch=lambda _: None
        )
        self.unreadable(image)
        with self.assertRaises(OSError):
            parts.ssh_keys(trust)
        with keys.open() as f:
            self.assertEqual(f.read(), "ssh-ed25519 AAAA admin\n")
        self.assertTrue((self.dir / "authorized_keys.central").exists(), "and it is tried again")

    def test_openssl_not_run_keeps_the_certificates(self) -> None:
        trust = SimpleNamespace(
            share=SimpleNamespace(names=lambda *_: ["a.crt"], has=lambda _: True),
            mode=None,
            manifest=None,
            fetch=lambda _: self.dir / "a.crt",
            gone_keep=lambda _: False,
        )
        fakes.patch_all(self, [(paths, "ETC", self.dir), (shell, "succeeds", lambda *_, **__: False)])
        self.assertTrue(parts._authorities(trust)[1])

    def test_systemctl_not_answering_is_not_no_failed_unit(self) -> None:
        fakes.patch_all(self, [(shell, "run", lambda *c, **_: subprocess.CompletedProcess(c, shell.TOO_LONG, "", ""))])
        with self.assertRaises(OSError):
            status.failed_units(None)


class Firmware(Unread):
    def test_the_catalog_and_the_removed_ones_are_not_written_over(self) -> None:
        known = self.file("firmware.map", "a\tfirmware-a\n")
        removed = self.file("by-hand", "firmware-a\n")
        history = self.dir / "history.log"
        history.write_text("\nCommandline: apt remove x\nRemove: firmware-b:all (1)\nEnd-Date: now\n")
        fakes.patch_all(self, [(by_hand, "REMOVED", removed), (by_hand, "HISTORY", self.dir)])
        fakes.patch_all(self, [(catalog, "CATALOG", known)])
        self.kept(removed, "firmware-a\n", by_hand.removed)
        self.unreadable(known)
        with self.assertRaises(OSError):
            catalog._read()

    def test_a_package_dpkg_does_not_list_is_not_copied(self) -> None:
        fakes.patch_all(self, [(catalog, "files_of", lambda _: [])])
        with self.assertRaises(OSError):
            from_stick._copy(self.dir, "firmware-a")

    def test_modinfo_not_answering_is_not_no_firmware(self) -> None:
        answer = lambda *c, **_: subprocess.CompletedProcess(c, shell.TOO_LONG, "", "")  # noqa: E731
        fakes.patch_all(self, [(shell, "run", answer)])
        with self.assertRaises(OSError):
            drivers.declared({"a"})


class Screen(unittest.TestCase):
    def test_x_not_answering_keeps_the_monitors(self) -> None:
        async def silent(*_: object) -> str:
            return ""

        fakes.patch_all(self, [(monitors.shell, "answer", silent)])
        kept = monitors.Monitors()
        kept.connected = [monitors.Monitor("A")]
        asyncio.run(kept.arrange(fakes.layers()))
        self.assertEqual([m.name for m in kept.connected], ["A"])

    def test_systemd_not_answering_is_not_stopped(self) -> None:
        fakes.patch_all(self, [(remote.shell, "succeeds", lambda *_, **__: False)])
        fakes.patch_all(self, [(remote.shell, "code", lambda *_, **__: 1), (remote.shell, "active", lambda _: False)])
        fakes.patch_all(self, [(remote.events, "event", lambda _: None)])
        self.assertFalse(remote.stop())


if __name__ == "__main__":
    unittest.main()
