"""The start of the device: its name, the settings of before, the boot menu, the initramfs, the boot splash, the trust
store. The commands are stood in for."""

import socket
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from fakes import Device
from otr import apt, authorities, boot, boot_menu, colours, device, files, hardware, initramfs, net, paths
from otr import shell, splash, steps
from otr.settings import apply as settings_apply
from otr.settings import save

NAME = "thinclient-3af1d7"


class Started(Device):
    def setUp(self) -> None:
        super().setUp()
        self.ran: list[str] = []
        self.failing = ""
        self.patch(shell, "succeeds", self.succeeds)

    def succeeds(self, *command: object, **_: object) -> bool:
        line = " ".join(map(str, command))
        self.ran.append(line)
        return not (self.failing and self.failing in line)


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

    def test_the_kiosk_may_use_the_tpm(self) -> None:
        for members, done in ((["kiosk"], 0), ([], 1)):
            with mock.patch.object(boot.grp, "getgrnam", lambda _, m=members: mock.Mock(gr_mem=m)):
                boot.tpm_for_the_kiosk()
            self.assertEqual(len(self.ran), done)
        with mock.patch.object(boot.grp, "getgrnam", mock.Mock(side_effect=KeyError)):
            boot.tpm_for_the_kiosk()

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


class Initramfs(Started):
    def setUp(self) -> None:
        super().setUp()
        for name in ("ETC", "LOCK", "FITTED"):
            self.patch(initramfs, name, self.folder / name)
        self.patch(net, "SYS", self.folder / "net")
        initramfs.ETC.mkdir()
        (initramfs.ETC / "update-initramfs.conf").write_text("# x\nupdate_initramfs=yes\n")
        (initramfs.ETC / "initramfs.conf").write_text("MODULES=most\nBUSYBOX=auto\n")
        (initramfs.ETC / "modules").write_text("# list\ne1000e\n")

    def adapter(self, where: str, driver: str) -> None:
        (self.folder / where / "device").mkdir(parents=True)
        (self.folder / "drivers" / driver).mkdir(parents=True)
        (self.folder / where / "device/driver").symlink_to(self.folder / "drivers" / driver)

    def test_fitted_once_without_the_wifi(self) -> None:
        self.adapter("sys/class/drm/card1", "i915")
        self.adapter("net/en0", "e1000e")
        self.adapter("net/en1", "r8169")
        self.adapter("net/wl0", "iwlwifi")
        uses = {"iwlwifi": "cfg80211\n", "r8169": "libphy,mdio\n"}
        said = lambda *c, **_: subprocess.CompletedProcess(c, 0, uses.get(c[-1], ""), "")
        with mock.patch.object(shell, "run", said):
            initramfs.fit()
            initramfs.fit()
        self.assertEqual((initramfs.ETC / "initramfs.conf").read_text(), "MODULES=dep\nBUSYBOX=auto\n")
        self.assertEqual((initramfs.ETC / "modules").read_text(), "# list\ne1000e\ni915\nr8169\n")
        self.assertEqual([line for line in self.ran if "initramfs" in line], ["update-initramfs -u"])

    def test_a_driver_nothing_is_known_of_is_fitted_at_a_later_start(self) -> None:
        self.adapter("net/wl0", "iwlwifi")
        broken = subprocess.CompletedProcess([], 1, "", "modinfo: broken")
        with mock.patch.object(shell, "run", lambda *_, **__: broken), self.assertRaisesRegex(OSError, "broken"):
            initramfs.fit()
        self.assertEqual((initramfs.ETC / "modules").read_text(), "# list\ne1000e\n")
        self.assertFalse(initramfs.FITTED.exists())

    def test_settings_that_cannot_be_read_are_not_written_over(self) -> None:
        (initramfs.ETC / "update-initramfs.conf").unlink()
        with self.assertRaises(OSError), initramfs.held():
            pass
        self.assertFalse((initramfs.ETC / "update-initramfs.conf").exists())

    def test_held_while_packages_change(self) -> None:
        file = initramfs.ETC / "update-initramfs.conf"
        with self.assertRaises(KeyError), initramfs.held():
            self.assertEqual(file.read_text(), "# x\nupdate_initramfs=no # held by OpenThinRDP\n")
            raise KeyError
        self.assertEqual(file.read_text(), "# x\nupdate_initramfs=yes\n")
        file.write_text("# x\nupdate_initramfs=no # held by OpenThinRDP\n")  # the power went off in the middle
        with initramfs.held():
            pass
        self.assertEqual(file.read_text(), "# x\nupdate_initramfs=yes\n")

    def test_one_at_a_time(self) -> None:
        self.patch(initramfs, "WAIT", 0)
        with files.locked(initramfs.LOCK, 0), self.assertRaisesRegex(OSError, "held the lock"):
            initramfs.rebuild()
        self.failing = "update-initramfs"
        with self.assertRaisesRegex(OSError, "update-initramfs failed"):
            initramfs.rebuild()


class Splash(Started):
    def setUp(self) -> None:
        super().setUp()
        home = self.folder / "home"
        for folder in (home / "branding", self.folder / "theme"):
            folder.mkdir(parents=True)
        for name in ("splash", "splash-card"):
            (home / f"branding/{name}.png").write_text(name)
        self.patch(paths, "HOME", home)
        self.patch(paths, "SITE", self.folder / "image")
        self.patch(paths, "DEFAULTS", self.folder / "defaults")
        self.patch(splash, "THEME", self.folder / "theme")
        self.patch(splash, "SHOWN", self.folder / "kept/splash-applied")
        self.patch(initramfs, "LOCK", self.folder / "initramfs.lock")
        self.patch(device, "installed", lambda: True)
        (splash.THEME / splash.SCRIPT).write_text(
            "Window.SetBackgroundTopColor(0, 0, 0);\nWindow.SetBackgroundBottomColor(0, 0, 0);\nlogo.image = 1;\n"
        )
        self.colours("#1b2733", "#000000")
        splash.main(["theme"])

    def colours(self, top: str, bottom: str) -> None:
        (self.folder / "image").write_text(f"BG_TOP={top}\nBG_BOTTOM={bottom}\n")

    def shown(self) -> tuple[str, list[str]]:
        script = (splash.THEME / splash.SCRIPT).read_text().splitlines()
        return (splash.THEME / splash.LOGO).read_text(), [line.partition("Color")[2] for line in script[:2]]

    def test_the_colours_as_plymouth_writes_them(self) -> None:
        self.assertEqual(self.shown(), ("splash", ["(0.106, 0.153, 0.200);", "(0.000, 0.000, 0.000);"]))
        self.assertEqual(self.ran, [])

    def test_the_first_time_what_the_theme_shows_is_in_the_initramfs(self) -> None:
        self.settings(BG_TOP="#336699")  # of the device: never on the boot splash
        splash.check()
        splash.check()
        self.assertEqual(self.ran, [])

    def test_the_picture_of_the_folder_goes(self) -> None:
        (splash.THEME / splash.LOGO).write_text("of the management folder")
        splash.check()
        self.assertIn("--unit=openthinrdp-splash", self.ran[0])
        self.assertEqual(splash.main([]), 0)
        self.assertEqual(self.ran[1:], ["update-initramfs -u"])
        self.assertEqual(self.shown()[0], "splash")
        splash.check()
        self.assertEqual(len(self.ran), 2)

    def test_a_failure_is_tried_again(self) -> None:
        splash.check()
        self.colours("#336699", "#000000")
        self.failing = "update-initramfs"
        self.assertEqual(splash.main([]), 1)
        self.assertIn("update-initramfs failed, tried again at the next report", self.events())
        splash.check()
        self.assertIn("openthinrdp-splash", self.ran[-1])

    def test_light_colours_and_the_card(self) -> None:
        """A picture of the site has no card beside it: it was looked for all the same."""
        dark, light = colours.background("", ""), colours.background("#eef2f6", "#c8d2dc")
        self.assertEqual([splash.picture(*ends).name for ends in (dark, light)], ["splash.png", "splash-card.png"])
        (paths.HOME / "branding/splash-card.png").unlink()
        self.assertEqual(splash.picture(*light).name, "splash.png")

    def test_colours(self) -> None:
        self.assertEqual(colours.rgb("#ff8000", "#000000"), (1.0, 128 / 255, 0.0))
        self.assertEqual(colours.rgb("blue", "#ffffff"), (1.0, 1.0, 1.0))
        for ends, light in ((("#ffffff", "#808080"), True), (("#336699", "#000000"), False)):
            self.assertEqual(colours.is_light(*(colours.rgb(end, "") for end in ends)), light)


class Authorities(Started):
    def setUp(self) -> None:
        super().setUp()
        self.patch(authorities, "OURS", self.folder / "ca")
        self.patch(authorities, "STORE", self.folder / "store/openthinrdp")
        authorities.OURS.mkdir()

    def store(self) -> list[str]:
        """What of it is there, and what an attempt left beside it."""
        top = authorities.STORE.parent
        return sorted(path.relative_to(top).as_posix() for path in top.rglob("*") if path.is_file())

    def test_the_set_of_now(self) -> None:
        (authorities.OURS / "a.crt").write_text("A")
        authorities.install()
        authorities.install()
        self.assertEqual((self.store(), len(self.ran)), (["openthinrdp/a.crt"], 1))
        (authorities.OURS / "a.crt").unlink()
        authorities.install("0 from the manager")
        self.assertEqual(self.store(), [])
        self.assertIn("certificate authorities of the site: 0 in the system trust store (0 from", self.events())

    def test_a_copy_that_fails_changes_nothing(self) -> None:
        (authorities.OURS / "a.crt").write_text("A")
        authorities.install()
        (authorities.OURS / "b.crt").write_text("B")
        with mock.patch.object(Path, "write_bytes", side_effect=OSError("disk full")), self.assertRaises(OSError):
            authorities.install()
        self.assertEqual(self.store(), ["openthinrdp/a.crt"])

    def test_not_in_use_is_still_to_do(self) -> None:
        """A trust store the system did not take was never tried again."""
        (authorities.OURS / "a.crt").write_text("A")
        self.failing = "update-ca-certificates"
        for _ in range(2):
            with self.assertRaisesRegex(OSError, "update-ca-certificates failed"):
                authorities.install()
        self.failing = ""
        authorities.install()
        self.assertEqual((self.store(), len(self.ran)), (["openthinrdp/a.crt"], 3))

    def test_the_last_one_taken_away_is_still_to_do_until_the_system_knows(self) -> None:
        """An authority the site no longer trusts stayed trusted, with nothing left to compare."""
        (authorities.OURS / "a.crt").write_text("A")
        authorities.install()
        (authorities.OURS / "a.crt").unlink()
        for broken in (mock.Mock(return_value=False), mock.Mock(side_effect=SystemExit("the power went"))):
            with mock.patch.object(shell, "succeeds", broken), self.assertRaises((OSError, SystemExit)):
                authorities.install()
        self.ran.clear()
        for _ in range(2):
            authorities.install()
        self.assertEqual((self.store(), self.ran), ([], ["update-ca-certificates --fresh"]))


class WholeStart(Started):
    def test_nothing_needs_the_network_nor_the_step_before(self) -> None:
        """Every step in turn, and each broken: the start goes on and says which."""
        names = [step.__name__ for step in boot.STEPS]

        def broken(name: str):
            step = mock.Mock(side_effect=OSError("broken"))
            step.__name__ = name
            return step

        with mock.patch.object(boot, "STEPS", [broken(name) for name in names]):
            self.assertEqual(boot.main([]), 0)
        self.assertEqual([line.split(": ")[1].split()[0] for line in self.events().splitlines()], names)

    def test_a_raspberry_pi_has_no_grub(self) -> None:
        done: list[str] = []
        with (
            mock.patch.object(boot_menu, "set_up", lambda: done.append("menu")),
            mock.patch.object(initramfs, "fit", lambda: done.append("initramfs")),
        ):
            for pc in (True, False):
                grub = self.folder / "grub.cfg"
                grub.touch() if pc else grub.unlink()
                with mock.patch.object(device, "GRUB", grub):
                    boot.start_of_the_disk()
        self.assertEqual(done, ["menu", "initramfs"])
