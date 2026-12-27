"""The start of the device: its name, the settings of before, the boot menu, the initramfs, the boot splash, the trust
store. The commands are stood in for."""

import socket
import unittest
from pathlib import Path
from unittest import mock

from boot_room import NAME, Started
from otr import (
    apt,
    boot,
    boot_menu,
    files,
    hardware,
    net,
    steps,
)
from otr.settings import apply as settings_apply
from otr.settings import save


class Steps(Started):
    def setUp(self) -> None:
        super().setUp()
        self.patch(net, "SYS", self.folder / "net")
        self.patch(hardware, "network", lambda: mock.Mock(main="en0"))
        self.patch(socket, "gethostname", lambda: "thinclient")
        self.patch(settings_apply, "HOSTS", self.folder / "hosts")
        self.saved: list[dict[str, str]] = []
        self.wrong: list[str] = []
        self.patch(save, "save", self.save)
        (self.folder / "net/en0").mkdir(parents=True)
        (self.folder / "net/en0/address").write_text("00:1b:2c:3a:f1:d7\n")

    def save(self, given: dict[str, str], _device: object) -> tuple[bool, list[str]]:
        self.saved.append(given)
        return not self.wrong, self.wrong

    def test_a_new_device_takes_the_name_of_its_adapter(self) -> None:
        boot.own_name()
        self.assertEqual((self.saved, self.ran), ([{"HOSTNAME": NAME}], []))
        self.assertIn(f"name of this device: {NAME} (from its MAC address)\n", self.events())

    def test_its_name_does_not_depend_on_the_other_settings(self) -> None:
        self.wrong = ["- BROKER is not valid", "- WAKE_MAC is not valid"]
        boot.own_name()
        self.assertEqual(self.ran, [f"hostnamectl set-hostname {NAME}"])
        self.assertIn(f"127.0.1.1\t{NAME}.example.test\t{NAME}\n", (self.folder / "hosts").read_text())
        self.assertIn("fix them in the settings dialog: BROKER is not valid;WAKE_MAC is not valid", self.events())

    def test_a_device_with_a_name_or_without_an_adapter_keeps_what_it_has(self) -> None:
        with mock.patch.object(socket, "gethostname", lambda: "counter-2"):
            boot.own_name()
        (self.folder / "net/en0/address").write_text("")
        boot.own_name()
        self.assertEqual((self.saved, self.ran, self.events()), ([], [], ""))

    def found_in_the_domain(self, folder: str) -> str:
        old = self.folder / "share-from-domain"
        old.write_text(folder)
        with mock.patch.object(boot, "OLD_SHARE", old):
            boot.keep_old_share()
        return "kept" if old.exists() else "gone"

    def test_the_folder_a_version_before_found_in_the_domain(self) -> None:
        self.assertEqual(self.found_in_the_domain("\\\\fs\\Share\\Devices\r\n"), "gone")
        self.assertEqual(self.saved, [{"MGMT_SHARE": "\\\\fs\\Share\\Devices"}])
        self.assertIn("management folder \\\\fs\\Share\\Devices kept as a setting", self.events())
        self.assertEqual(self.found_in_the_domain("not a folder; reboot\n"), "gone")
        self.settings(MGMT_SHARE="//fs/own")
        self.assertEqual(self.found_in_the_domain("//fs/other/folder\n"), "gone")
        self.assertEqual(len(self.saved), 1)

    def test_that_folder_is_tried_again_while_a_setting_is_wrong(self) -> None:
        self.wrong = ["- BROKER is not valid"]
        self.assertEqual(self.found_in_the_domain("//fs/other/folder\n"), "kept")
        self.assertIn("tried again at the next start: BROKER is not valid", self.events())

    def test_a_full_disk_is_said_at_every_start(self) -> None:
        for _ in range(2):
            with mock.patch.object(boot.disk, "lacks", lambda _: "not enough room on the disk: 10 MB free"):
                boot.nearly_full_disk()
        self.assertEqual(self.events().count("the disk is nearly full (not enough room on the disk: 10 MB free)"), 2)

    def test_the_kerberos_of_nobody_goes_and_the_rest_stays(self) -> None:
        file = self.folder / "environment"
        file.write_text("LANG=it_IT.UTF-8\nKRB5_CONFIG=/dev/null\nX=1\n")
        with mock.patch.object(boot, "ENVIRONMENT", file):
            boot.environment()
        self.assertEqual(file.read_text(), "LANG=it_IT.UTF-8\nX=1\n")

    def test_package_lists_only_where_there_are_none(self) -> None:
        with mock.patch.object(boot, "LISTS", self.folder / "lists"):
            boot.first_package_lists()
            self.assertIn("--on-active=60", self.ran[0])
            (self.folder / "lists").mkdir()
            (self.folder / "lists/mirror_dists_trixie_InRelease").touch()
            boot.first_package_lists()
        self.assertEqual(len(self.ran), 1)
        for fetched, code in ((True, 0), (False, 1)):
            with mock.patch.object(apt, "refresh", lambda now, fetched=fetched: fetched):
                self.assertEqual(boot.main(["lists"]), code)

    def test_a_step_that_fails_stops_no_other(self) -> None:
        done: list[str] = []

        def breaks() -> None:
            raise OSError("no such thing")

        def works() -> None:
            done.append("done")

        steps.each("boot", (breaks, works))
        self.assertEqual(done, ["done"])
        self.assertIn("boot: breaks failed: no such thing", self.events())


class Units(unittest.TestCase):
    def test_a_step_of_the_start_never_holds_it_for_ever(self) -> None:
        """A oneshot unit waits without end: what others come after has its limit."""
        # -report, -schedule, -firmware, -smartcard have none on purpose: what they launch has its own limit, and apt or
        # a script of the site cut half way is worse
        units = Path(__file__).parents[2] / "rootfs/etc/systemd/system"
        endless = [
            unit.name
            for unit in sorted(units.glob("*.service"))
            if "\nType=oneshot\n" in (text := unit.read_text(encoding="utf-8"))
            and "\nBefore=" in text
            and "\nTimeoutStartSec=" not in text
        ]
        self.assertEqual(endless, [])


class Menu(Started):
    BEFORE = 'GRUB_DEFAULT=0\nGRUB_TIMEOUT=5\nGRUB_CMDLINE_LINUX_DEFAULT="quiet"\n#GRUB_DISABLE_OS_PROBER=false\n'

    def setUp(self) -> None:
        super().setUp()
        for name in ("SETTINGS", "BESIDE", "DONE", "DONE_BESIDE"):
            self.patch(boot_menu, name, self.folder / name)
        boot_menu.SETTINGS.write_text(self.BEFORE)

    def lines(self) -> list[str]:
        return boot_menu.SETTINGS.read_text().splitlines()

    def test_silent_once(self) -> None:
        boot_menu.set_up()
        boot_menu.set_up()
        silent = f'GRUB_CMDLINE_LINUX_DEFAULT="{files.value(boot_menu.QUIET)}"'
        kept = ["GRUB_DEFAULT=0", "#GRUB_DISABLE_OS_PROBER=false"]
        self.assertEqual(self.lines(), [*kept, "GRUB_TIMEOUT=0", "GRUB_TIMEOUT_STYLE=hidden", silent])
        self.assertIn("quiet splash ", silent)
        self.assertEqual(self.ran, ["update-grub"])

    def test_a_file_written_by_hand_without_its_last_line_end(self) -> None:
        boot_menu.SETTINGS.write_text("GRUB_DEFAULT=0")
        boot_menu.set_up()
        self.assertEqual(self.lines()[:2], ["GRUB_DEFAULT=0", "GRUB_TIMEOUT=0"])

    def test_beside_windows_the_menu_stays(self) -> None:
        boot_menu.BESIDE.touch()
        boot_menu.set_up()
        for line in ("GRUB_TIMEOUT=5", "GRUB_TIMEOUT_STYLE=menu", "GRUB_DISTRIBUTOR=OpenThinRDP"):
            self.assertEqual(self.lines().count(line), 1)
        self.assertIn("GRUB_DISABLE_OS_PROBER=false", self.lines())
        self.assertNotIn("GRUB_TIMEOUT=0", self.lines())
        self.assertEqual(self.ran, ["update-grub"])

    def test_the_words_for_the_kernel_cannot_be_read(self) -> None:
        self.patch(boot_menu, "QUIET", self.folder / "gone")
        with self.assertRaises(OSError):
            boot_menu.set_up()
        self.assertEqual(boot_menu.SETTINGS.read_text(), self.BEFORE)

    def test_tried_again_when_it_fails(self) -> None:
        self.failing = "update-grub"
        with self.assertRaisesRegex(OSError, "update-grub failed"):
            boot_menu.set_up()
        self.failing = ""
        boot_menu.set_up()
        boot_menu.set_up()
        self.assertEqual(len(self.ran), 2)
