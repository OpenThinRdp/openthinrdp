"""Broadcom's own Wi-Fi driver: which card gets it, for which kernels it is built, what stays of its build."""

import tempfile
from pathlib import Path
from unittest import mock

import debs
from otr import apt, device, events, files, hardware, shell
from otr.broadcom import build, card

FREE, OTHER, OLD = "0000:02:00.0", "0000:00:14.3", "0000:03:00.0"
KERNEL = "9.9-otrtest"


class Device(debs.Mirror):
    def setUp(self) -> None:
        super().setUp()
        self.said: list[str] = []
        self.asked: list[str] = []
        self.sys, self.card = self.folder / "sys", self.folder / "wl-card"
        for target, name, value in (
            (events, "event", self.said.append),
            (hardware, "SYS", self.sys),
            (card, "CARD", self.card),
            (build, "CARD", self.card),
        ):
            self.replace(mock.patch.object(target, name, value))


class Start(Device):
    known = "pci:v*d*sv*sd*bc02sc80i*\n"
    loads = True

    def setUp(self) -> None:
        super().setUp()
        self.replace(mock.patch.object(shell, "output", lambda *command: self.known))
        self.replace(mock.patch.object(shell, "succeeds", self.succeeds))
        self.replace(mock.patch.object(card, "REFUSED", self.folder / "refused"))
        self.plug(OTHER, "8086", "7740")
        self.plug(FREE, "14e4", "4727")
        (self.sys / f"bus/pci/devices/{FREE}/bcma0:1/net/wlan0").mkdir(parents=True)

    def plug(self, address: str, vendor: str, ident: str) -> None:
        folder = self.sys / "bus/pci/devices" / address
        folder.mkdir(parents=True)
        for name, value in (("vendor", f"0x{vendor}"), ("device", f"0x{ident}"), ("class", "0x028000")):
            (folder / name).write_text(f"{value}\n")
        (folder / "modalias").write_text(f"pci:v0000{vendor.upper()}d0000{ident}sv00001028sd00000016bc02sc80i00\n")

    def succeeds(self, *command: str) -> bool:
        self.asked.append(" ".join(command))
        return self.loads or command != ("modprobe", "wl")

    def test_only_a_card_no_free_driver_runs(self) -> None:
        card.main()
        self.assertEqual((self.asked, self.said), (["udevadm settle -t 20"], []))
        self.assertFalse(self.card.exists())
        self.plug(OLD, "14e4", "4331")
        self.asked.clear()
        card.main()
        _settle, free, wl = self.asked
        self.assertEqual((free, wl), ("modprobe -r b43 b43legacy brcmsmac bcma ssb", "modprobe wl"))
        self.assertEqual(self.card.read_text(), f"{OLD}\n")

    def test_refused_by_secure_boot(self) -> None:
        self.plug(OLD, "14e4", "4331")
        for loaded in ("brcmsmac", "bcma", "cfg80211"):
            (self.sys / "module" / loaded).mkdir(parents=True)
        self.loads = False
        with mock.patch.object(hardware, "secure_boot", return_value=True):
            card.main()
        self.assertTrue(card.REFUSED.exists())
        self.assertIn("refused with Secure Boot on", self.said[0])
        # those taken away come back, and no other
        self.assertEqual(self.asked[-3:], ["modprobe wl", "modprobe brcmsmac", "modprobe bcma"])

    def test_a_kernel_without_it(self) -> None:
        self.known = ""
        card.main()
        self.assertEqual(self.said, [])
        self.card.write_text(f"{OLD}\n")
        card.main()
        self.assertRegex(self.said[0], f"card {OLD} needs Broadcom's driver .wl., not built for the kernel .* yet")
        self.assertEqual(self.asked, [])

    def test_the_disk_in_another_computer(self) -> None:
        self.card.write_text(f"{OLD}\n")
        with mock.patch.object(hardware, "wifi_cards", return_value=[]):
            card.main()
        self.assertEqual((self.asked, self.card.exists()), ([], False))


class Build(Device):
    """broadcom-sta-dkms here only leaves a module where DKMS would."""

    def setUp(self) -> None:
        super().setUp()
        self.modules, self.boot = self.folder / "modules", self.folder / "boot"
        self.boot.mkdir()
        made = tempfile.TemporaryDirectory(prefix="otrtest-", dir="/var/lib")
        self.addCleanup(made.cleanup)
        for target, name, value in (
            (build, "MODULES", self.modules),
            (build, "BOOT", self.boot),
            (build, "DKMS", Path(made.name)),
            (build, "LOG", self.folder / "log"),
            (apt, "UPDATED", self.folder / "updated"),
            (apt, "DAILY", self.folder / "daily"),
            (device, "installed", lambda: True),
            (shell, "succeeds", self.succeeds),
        ):
            self.replace(mock.patch.object(target, name, value))
        module = f"{made.name.lstrip('/')}/1.0/{KERNEL}/x86_64/module/wl.ko.xz"
        self.deb("broadcom-sta-dkms", "1.0-2", files=[module], Depends="otrtest-compiler")
        self.deb("otrtest-compiler")
        self.kernel(KERNEL)
        apt.refresh(now=True)

    def kernel(self, name: str) -> None:
        (self.modules / name / "kernel").mkdir(parents=True)
        (self.boot / f"vmlinuz-{name}").touch()
        self.deb(f"linux-headers-{name}")

    def succeeds(self, *command: str) -> bool:
        self.asked.append(" ".join(command))
        return True

    def test_only_the_module_stays(self) -> None:
        there = apt.installed()
        self.assertEqual(build.main([KERNEL]), 0)
        self.assertIn("wl.ko.xz", (self.modules / KERNEL / "extra/wl.ko.xz").read_text())
        self.assertEqual(self.asked[-1], f"depmod -a {KERNEL}")
        self.assertEqual(apt.installed(), there)

    def test_a_module_depmod_does_not_take_does_not_count(self) -> None:
        with mock.patch.object(shell, "succeeds", lambda *command: command[0] != "depmod"):
            self.assertEqual(build.main([KERNEL]), 1)
        self.assertEqual(list(self.modules.glob("*/extra/wl.ko*")), [])

    def test_a_module_cut_off_before_depmod_is_indexed(self) -> None:
        extra = self.modules / KERNEL / "extra"
        extra.mkdir()
        (extra / "wl.ko.xz").touch()
        self.card.write_text(f"{OLD}\n")
        build.new()
        self.assertIn(f"depmod -a {KERNEL}", self.asked)

    def test_a_write_cut_short_leaves_no_module_to_be_taken_for_one(self) -> None:
        full = OSError(28, "No space left on device")
        with mock.patch.object(files.os, "fsync", side_effect=full), self.assertRaises(OSError):
            build.main([KERNEL])
        self.assertEqual(list(self.modules.glob("*/extra/wl.ko*")), [])

    def test_the_tools_of_a_build_cut_by_a_power_cut_go_at_the_next_round(self) -> None:
        there = apt.installed()
        # nothing runs after the cut, the removal of the tools neither
        with mock.patch.object(apt, "remove", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            build.main([KERNEL])
        self.deb("otrtest-of-the-site")
        apt.refresh(now=True)
        apt.add("otrtest-of-the-site")
        build.new()
        self.assertEqual(apt.installed().keys() - there.keys(), {"otrtest-of-the-site"})

    def test_what_apt_would_take_with_them_stays(self) -> None:
        before = apt.installed().keys()
        with mock.patch.object(apt, "remove", side_effect=apt.Refused("apt would take other with them")) as remove:
            self.assertEqual(build.main([KERNEL]), 0)
        added = {f"linux-headers-{KERNEL}", "broadcom-sta-dkms", "otrtest-compiler"}
        self.assertEqual((set(remove.call_args.args), apt.installed().keys() - before), (added, added))
        self.assertIn("the packages of the build of wl stayed: apt would take other", self.said[0])

    def test_each_new_kernel_of_a_device_with_such_a_card(self) -> None:
        self.kernel("9.8-otrtest")  # the module is not for this one
        apt.refresh(now=True)
        gone = self.modules / "6.1-gone/extra"
        gone.mkdir(parents=True)
        build.new()
        self.assertEqual(self.said, [])
        self.card.write_text(f"{OLD}\n")
        build.new()
        self.assertEqual([p.parent.parent.name for p in self.modules.glob("*/extra/wl.ko*")], [KERNEL])
        why = "not built for the kernel 9.8-otrtest: the module did not build for the kernel 9.8-otrtest; tried again"
        self.assertIn(why, self.said[0])
        self.assertIn(f"built for the kernel {KERNEL}, which came with Debian's updates", self.said[1])
        build.new()
        self.assertEqual(len(self.said), 3)  # the one that has it is not built again

    def test_a_kernel_whose_module_cannot_be_written_stops_no_other(self) -> None:
        self.kernel("9.8-otrtest")
        self.card.write_text(f"{OLD}\n")
        with mock.patch.object(build, "build", side_effect=OSError(28, "No space left on device")):
            build.new()
        self.assertEqual(len(self.said), 2)
        self.assertIn("No space left", self.said[1])

    def test_a_kernel_is_a_folder_of_modules(self) -> None:
        for wrong in (["6.1/../.."], ["6.1-none"], [], ["new", "x"]):
            self.assertEqual(build.main(wrong), 2)
