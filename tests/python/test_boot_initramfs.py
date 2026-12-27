"""The start of the device: its name, the settings of before, the boot menu, the initramfs, the boot splash, the trust
store. The commands are stood in for."""

import subprocess
from pathlib import Path
from unittest import mock

from boot_room import Started
from otr import (
    authorities,
    boot,
    boot_menu,
    colours,
    device,
    files,
    initramfs,
    net,
    paths,
    shell,
    splash,
)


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

        def broken(name: str) -> mock.Mock:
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
