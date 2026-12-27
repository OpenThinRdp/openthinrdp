"""A live stick: its partition, its first copy, and what goes onto the disk of an installation from it."""

import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from otr.install import keep
from stick_room import HERE, MINE, SHARED, put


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


if __name__ == "__main__":
    unittest.main()
