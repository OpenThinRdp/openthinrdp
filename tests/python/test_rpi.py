"""The move of a Raspberry Pi to the kernel of Raspberry Pi (otr/rpi.py): the boot files change last, and only when all
is there. The hooks of raspi-firmware are small stand-ins that read its settings file, as the real ones do."""

import subprocess
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

from otr import apt, rpi, signed

OF_DEBIAN = "enable_uart=1\nupstream_kernel=1\n"
SETTINGS = "CMA=256M\n"
NEW = "6.1-otrtest+rpt-rpi-v8"


class Move(unittest.TestCase):
    def setUp(self) -> None:
        made = tempfile.TemporaryDirectory()
        self.addCleanup(made.cleanup)
        self.folder = Path(made.name)
        self.etc, self.boot, self.firmware = (self.folder / name for name in ("etc", "boot", "firmware"))
        for name in ("default", "initramfs-tools", "kernel/postinst.d", "initramfs/post-update.d"):
            (self.etc / name).mkdir(parents=True)
        self.boot.mkdir()
        self.firmware.mkdir()
        self.settings = self.etc / "default/raspi-firmware"
        self.settings.write_text(SETTINGS)
        (self.etc / "default/raspi-extra-cmdline").write_text("quiet\n")
        (self.etc / "initramfs-tools/update-initramfs.conf").write_text("update_initramfs=yes\n")
        (self.firmware / "config.txt").write_text(OF_DEBIAN)
        self.hook("kernel/postinst.d", "kernel8.img")
        self.hook("initramfs/post-update.d", "initramfs8")
        self.asked: list[tuple[str, str]] = []  # the settings at each question to apt
        for target, name, value in (
            (rpi, "ETC", self.etc),
            (rpi, "BOOT", self.boot),
            (rpi, "FIRMWARE", self.firmware),
            (rpi, "KEYRING", self.folder / "keyrings/key.asc"),
            (apt, "refresh", lambda now=False: True),
            (apt, "add", self.installs),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def hook(self, folder: str, copy: str, then: str = "") -> None:
        hook = self.etc / folder / "z50-raspi-firmware"
        held = f"[ ! -r {self.settings} ] || . {self.settings}"  # as the real ones
        hook.write_text(f'#!/bin/sh\n{held}\ncp "$2" {self.firmware}/{copy}\n{then}')
        hook.chmod(0o755)

    def installs(self, *packages: str, options: tuple[str, ...] = ()) -> None:
        self.asked.append((" ".join(packages), self.settings.read_text()))
        # the postinst of a kernel reads the settings too, and goes on: else it makes no initramfs
        read = ["sh", "-c", f". {self.settings}; echo on"]
        self.assertEqual(subprocess.run(read, capture_output=True, text=True, check=True).stdout, "on\n")
        for name in (f"vmlinuz-{NEW}", f"initrd.img-{NEW}"):
            (self.boot / name).write_text(name)

    def config(self) -> str:
        return (self.firmware / "config.txt").read_text()

    def test_it_moves(self) -> None:
        self.assertTrue(rpi.due())
        rpi.switch()
        self.assertEqual(self.asked, [(" ".join(rpi.PACKAGES), SETTINGS + rpi.HOLD)])
        self.assertFalse(rpi.due())
        self.assertIn("dtoverlay=vc4-kms-v3d", self.config())
        cmdline = (self.firmware / "cmdline.txt").read_text()
        self.assertIn(" root=LABEL=RASPIROOT ", cmdline)
        self.assertIn(" rootwait quiet ", cmdline)
        self.assertEqual(cmdline.count("\n"), 1)
        self.assertEqual((self.firmware / "kernel8.img").read_text(), f"vmlinuz-{NEW}")
        self.assertEqual(list((self.etc / "default").iterdir()), [])
        updates = self.etc / "initramfs-tools/update-initramfs.conf"
        self.assertEqual(updates.read_text(), "update_initramfs=all\n")
        sources = (self.etc / "apt/sources.list.d/openthinrdp-raspberrypi.list").read_text()
        self.assertIn("archive.raspberrypi.com", sources)

    def test_packages_that_cannot_be_installed_leave_all_as_before(self) -> None:
        for settings in (SETTINGS, SETTINGS + rpi.HOLD):  # the second: a power cut held it before
            self.settings.write_text(settings)
            with mock.patch.object(apt, "add", side_effect=apt.Refused("no")), self.assertRaises(apt.Refused):
                rpi.switch()
            self.assertEqual((self.settings.read_text(), self.config()), (SETTINGS, OF_DEBIAN))

    def test_no_lists_nothing_is_touched(self) -> None:
        with mock.patch.object(apt, "refresh", return_value=False), self.assertRaises(apt.Refused):
            rpi.switch()
        self.assertEqual((self.asked, self.config()), ([], OF_DEBIAN))

    def test_a_hook_that_fails_or_copies_nothing_leaves_the_configuration(self) -> None:
        for then in ("exit 1\n", "rm $2 " + str(self.firmware / "kernel8.img")):
            self.hook("kernel/postinst.d", "kernel8.img", then)
            with self.assertRaises(OSError):
                rpi.switch()
            self.assertEqual(self.config(), OF_DEBIAN)
            self.assertTrue(rpi.due())

    def test_debian_s_kernel_goes_only_once_started_with_the_other(self) -> None:
        old = [self.firmware / "vmlinuz-6.1+deb13-arm64", self.firmware / "initrd.img-6.1+deb13-arm64"]
        for file in old:
            file.touch()
        installed = mock.patch.object(apt, "installed", return_value={"linux-image-6.1+deb13-arm64": "1"})
        with installed, mock.patch.object(apt, "remove") as remove:
            rpi.drop_debian("6.1+deb13-arm64")
            remove.assert_not_called()
            rpi.drop_debian(NEW)
        remove.assert_called_once_with("linux-image-arm64", "linux-image-6.1+deb13-arm64")
        self.assertEqual([file.exists() for file in old], [False, False])


class Archive(unittest.TestCase):
    def test_their_key_and_only_what_is_needed_of_theirs(self) -> None:
        key = (rpi.DATA / "raspberrypi-archive.asc").read_bytes()
        self.assertEqual(signed.openpgp_fingerprints(key), ["CF8A1AF502A2AA2D763BAE7E82B129927FA3303E"])
        self.assertIn(f"signed-by={rpi.KEYRING}", (rpi.DATA / "raspberrypi.list").read_text())
        pins = (rpi.DATA / "raspberrypi.pref").read_text()
        self.assertIn("Package: *\nPin: origin archive.raspberrypi.com\nPin-Priority: -1\n", pins)
        self.assertTrue(set(rpi.PACKAGES) <= set(wanted(pins)))


def wanted(pins: str) -> Iterator[str]:
    for line in pins.splitlines():
        if line.startswith("Package: "):
            yield from line.split()[1:]


if __name__ == "__main__":
    unittest.main()
