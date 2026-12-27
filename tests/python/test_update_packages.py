"""The packages of Debian of an update, with the real apt and a mirror of small packages."""

import contextlib
import io
import os
import time
from pathlib import Path
from unittest import mock

import debs
from otr import apt, files, hardware, shell
from otr.updates import packages, work


class OfAnUpdate(debs.Mirror):
    def setUp(self) -> None:
        super().setUp()
        self.said: list[str] = []
        self.freerdp = packages.FREERDP_NEEDED + ".487442881+otr1"
        self.package = self.folder / "package"
        (self.package / "debs/amd64").mkdir(parents=True)
        (self.package / "debs/arm64").mkdir()
        for target, name, value in (
            (apt, "UPDATED", self.folder / "updated"),
            (apt, "DAILY", self.folder / "daily"),
            (work, "MISSING", self.folder / "missing"),
            (work, "DIR", self.folder),
            (packages.events, "event", self.said.append),
            (packages.device, "freerdp", lambda: self.freerdp),
            (packages, "OLD_KIOSK", self.folder / "kiosk.sh"),
            (packages, "OLD_NETWORK", self.folder / "ifup"),
            (packages, "GONE", ("otrtest-gone",)),
            (packages, "GONE_WITH_THE_OLD_KIOSK", ("otrtest-window",)),
            (packages.device, "architecture", lambda: "amd64"),
            (hardware, "SYS", self.folder),
        ):
            self.replace(mock.patch.object(target, name, value))

    def run_it(self, work_of: str) -> tuple[int, str]:
        said = io.StringIO()
        with contextlib.chdir(self.package), contextlib.redirect_stdout(said):
            return packages.main([work_of]), said.getvalue()

    def wants(self, *names: str) -> None:
        (self.package / "packages.amd64").write_text("".join(f"{name}\n" for name in names))

    def carries(self, name: str, version: str = "1", folder: str = "debs", **fields: str) -> Path:
        deb = self.deb(name, version, **fields)
        return deb.rename(self.package / folder / deb.name)

    def installed(self) -> dict[str, str]:
        return apt.installed("otrtest-*")

    def test_what_is_missing_is_installed(self) -> None:
        """Also a package removed whose settings stayed: "dpkg -s" still answers for it."""
        debs.dpkg("-i", self.deb("otrtest-vpn", settings=True))
        debs.dpkg("-r", "otrtest-vpn")
        self.wants("otrtest-vpn", "bash")
        files.write(work.MISSING, "of-before\n")
        code, said = self.run_it("listed")
        self.assertEqual((code, self.installed()), (0, {"otrtest-vpn": "1"}))
        self.assertIn("installing missing packages: otrtest-vpn\n", said)
        self.assertEqual((work.MISSING.exists(), self.said), (False, []))

    def test_what_cannot_be_installed_is_written_down(self) -> None:
        self.wants("otrtest-nowhere")
        code, said = self.run_it("listed")
        self.assertEqual((code, files.read(work.MISSING)), (0, "otrtest-nowhere\n"))
        self.assertIn("WARNING: not installed, apt refuses", said)
        self.assertEqual(
            self.said, ["software update: packages missing, the device runs without them: otrtest-nowhere"]
        )

    def test_a_pc_with_a_legacy_bios_does_not_get_secure_boot_back(self) -> None:
        self.wants("zstd", *packages.SECURE_BOOT)
        self.assertEqual(packages._wanted(self.package), ["zstd"])
        (self.folder / "firmware/efi").mkdir(parents=True)
        self.assertEqual(packages._wanted(self.package), ["zstd", *packages.SECURE_BOOT])

    def test_resolved_waits_for_the_new_network(self) -> None:
        packages.OLD_NETWORK.touch()
        self.wants("systemd-resolved")
        with mock.patch.object(apt, "add") as add, mock.patch.object(apt, "installed", return_value={}):
            packages._add(["systemd-resolved"])
        add.assert_not_called()

    def test_what_the_image_no_longer_has_goes_with_what_only_it_brought(self) -> None:
        for name, fields in (("otrtest-lib", {}), ("otrtest-gone", {"Depends": "otrtest-lib"}), ("otrtest-window", {})):
            self.deb(name, **fields)
        apt.refresh(now=True)
        apt.add("otrtest-gone", "otrtest-window")
        packages.OLD_KIOSK.touch()
        self.run_it("listed")
        self.assertEqual(self.installed(), {"otrtest-window": "1"})  # until the last session of the old kiosk is over
        packages.OLD_KIOSK.unlink()
        self.run_it("listed")
        self.assertEqual(self.installed(), {})

    def test_what_a_program_of_the_site_needs_stays(self) -> None:
        for deb in (self.deb("otrtest-gone"), self.deb("otrtest-site", Depends="otrtest-gone")):
            debs.dpkg("-i", deb)
        code, said = self.run_it("listed")
        self.assertEqual((code, set(self.installed())), (0, {"otrtest-gone", "otrtest-site"}))
        self.assertIn("kept, apt would take otrtest-site with them", said)

    def test_the_newer_ones_for_this_processor(self) -> None:
        debs.dpkg("-i", self.deb("otrtest-new", "1"))
        debs.dpkg("-i", self.deb("otrtest-old", "3"))
        self.carries("otrtest-new", "2")
        self.carries("otrtest-old", "2")
        self.carries("otrtest-pc", folder="debs/amd64")
        self.carries("otrtest-pi", folder="debs/arm64")
        self.carries("otrtest-other", Architecture="arm64")
        code, _ = self.run_it("carried")
        self.assertEqual(code, 0)
        self.assertEqual(self.installed(), {"otrtest-new": "2", "otrtest-old": "3", "otrtest-pc": "1"})
        back = [deb.name for deb in packages.debs(self.package, back=True)]
        self.assertEqual(back, ["otrtest-old_2_all.deb"])

    def test_nothing_of_the_update_follows_without_its_freerdp(self) -> None:
        for version in ("", "3.34.2~udp.202612250948.078ef8f20+otr1", "3.15.0+dfsg-2.1+deb13u3"):
            self.freerdp = version
            with self.subTest(version):
                code, said = self.run_it("carried")
                self.assertEqual((code, self.run_it("freerdp")[0]), (1, 1))
                self.assertIn(f"needs FreeRDP {packages.FREERDP_NEEDED} or later", said)

    def test_without_a_mirror_the_tpm_waits_and_the_rest_goes_in(self) -> None:
        self.replace(mock.patch.object(packages, "TPM", "otrtest-tpm"))
        self.carries("otrtest-tpm", Depends="otrtest-nowhere")
        self.carries("otrtest-rdp")
        self.assertEqual(self.run_it("carried")[0], 0)
        self.assertEqual((self.installed(), files.read(work.MISSING)), ({"otrtest-rdp": "1"}, "otrtest-tpm\n"))

    def test_ours_that_waited_is_installed_and_never_debian_s_in_its_place(self) -> None:
        self.replace(mock.patch.object(packages, "TPM", "otrtest-tpm"))
        self.carries("otrtest-tpm", "1+otr1", Depends="otrtest-lib")
        self.deb("otrtest-tpm", "2")  # Debian's
        self.run_it("carried")
        packages.retry_missing()
        self.assertEqual((self.installed(), files.read(work.MISSING)), ({}, "otrtest-tpm\n"))
        self.deb("otrtest-lib")  # the mirror of Debian answers now
        (work.DIR / "packages-retry").unlink()
        apt.refresh(now=True)
        packages.retry_missing()
        self.assertEqual(self.installed(), {"otrtest-lib": "1", "otrtest-tpm": "1+otr1"})
        self.assertFalse(work.MISSING.exists())
        self.assertFalse((work.DIR / "waiting").exists())  # not installed again from there

    def test_one_that_cannot_be_installed_stops_the_update_and_says_why(self) -> None:
        self.carries("otrtest-rdp", Depends="otrtest-nowhere")
        code, said = self.run_it("carried")
        self.assertEqual((code, self.installed()), (1, {}))
        self.assertRegex(said.splitlines()[-1], "ERROR: installing otrtest-rdp_1_all.deb: apt refuses")

    def test_packages_left_broken_stop_the_update_and_it_says_why(self) -> None:
        broken = self.deb("otrtest-app", Depends="otrtest-lib")
        shell.succeeds("dpkg", "--force-depends", "-i", broken)
        self.carries("otrtest-lib")
        code, said = self.run_it("carried")
        self.assertEqual((code, self.installed()), (1, {"otrtest-app": "1"}))
        self.assertRegex(said.splitlines()[-1], "ERROR: installing otrtest-lib_1_all.deb: .*Unmet dependencies")

    def test_what_a_replaced_package_had_brought_goes(self) -> None:
        self.deb("otrtest-cpp")
        self.deb("otrtest-utils", Depends="otrtest-cpp")
        apt.refresh(now=True)
        apt.add("otrtest-utils")
        self.carries("otrtest-tools", Conflicts="otrtest-utils", Replaces="otrtest-utils")
        self.assertEqual(self.run_it("carried")[0], 0)
        self.assertEqual(self.installed(), {"otrtest-tools": "1"})


class WithoutAMirror(debs.Mirror):
    """What is asked of apt, and what stays written."""

    def setUp(self) -> None:
        super().setUp()
        self.here: dict[str, str] = {}
        self.asked: list[tuple[object, ...]] = []
        self.said: list[str] = []
        for target, name, value in (
            (work, "MISSING", self.folder / "missing"),
            (work, "DIR", self.folder),
            (packages, "OLD_KIOSK", self.folder / "kiosk.sh"),
            (packages, "OLD_NETWORK", self.folder / "ifup"),
            (packages.events, "event", self.said.append),
            (packages.shell, "succeeds", lambda *command: self.asked.append(command) or True),
            (apt, "installed", lambda *_: self.here),
            (apt, "orphans", list),
            (apt, "sweep", lambda _: None),
            *((apt, name, self.record(name)) for name in ("finish", "refresh", "add", "remove")),
        ):
            self.replace(mock.patch.object(target, name, value))

    def record(self, step: str) -> object:
        return lambda *args, **_: self.asked.append((step, *args))

    def removed(self) -> set[object]:
        return {name for step, *names in self.asked if step == "remove" for name in names}

    def test_what_the_image_of_before_had_goes(self) -> None:
        for name in ("fuse3", "plymouth-themes", "hsetroot", "yad", "xprintidle", "xdotool", "openbox"):
            with self.subTest(name):
                self.asked.clear()
                self.here = {name: "1"}
                packages._drop()
                self.assertIn(name, self.removed())
        self.asked.clear()
        self.here = {"bash": "1"}
        packages._drop()
        self.assertEqual(self.asked, [])

    def test_the_network_of_before_is_never_swept_away(self) -> None:
        self.here = {"ifupdown": "1", "dhcpcd-base": "1", "bash": "1"}
        (self.folder / "packages.amd64").write_text("bash\n")
        with mock.patch.object(packages.device, "architecture", lambda: "amd64"):
            self.assertEqual(packages.listed(self.folder), 0)
        marked = [command for command in self.asked if command[0] == "apt-mark"]
        self.assertEqual(marked, [("apt-mark", "manual", "ifupdown", "dhcpcd-base"), ("apt-mark", "manual", "bash")])

    def test_secure_boot_only_on_uefi(self) -> None:
        (self.folder / "packages.amd64").write_text("shim-signed\ngrub-efi-amd64-signed\nzstd\n")
        with (
            mock.patch.object(packages.device, "architecture", lambda: "amd64"),
            mock.patch.object(packages.hardware, "uefi", lambda: False),
        ):
            self.assertEqual(packages._wanted(self.folder), ["zstd"])

    def test_what_was_missing_is_forgotten_before_the_new_list(self) -> None:
        work.MISSING.write_text("old\n")
        (self.folder / "waiting").mkdir()
        packages._add([])
        self.assertFalse(work.MISSING.exists() or (self.folder / "waiting").exists())
        self.assertEqual(self.asked, [])

    def test_tried_again_once_an_hour_at_most(self) -> None:
        work.MISSING.write_text("vpn\n")
        packages.retry_missing()
        self.assertEqual(self.asked, [("finish",), ("refresh",), ("add", "vpn")])
        self.assertFalse(work.MISSING.exists())
        self.assertEqual(self.said, ["software update: the packages that were missing are installed now: vpn"])
        work.MISSING.write_text("vpn\n")
        self.asked.clear()
        packages.retry_missing()
        self.assertEqual(self.asked, [])
        os.utime(self.folder / "packages-retry", (time.time() - 3601,) * 2)
        packages.retry_missing()
        self.assertIn(("add", "vpn"), self.asked)

    def test_the_tpm_of_debian_never_takes_the_place_of_ours(self) -> None:
        work.MISSING.write_text(f"vpn {packages.TPM}\n")
        packages.retry_missing()
        self.assertEqual((self.asked[-1], files.read(work.MISSING)), (("add", "vpn"), f"{packages.TPM}\n"))
        self.assertEqual(self.said, ["software update: the packages that were missing are installed now: vpn"])
        (self.folder / "packages-retry").unlink()
        self.asked.clear()
        packages.retry_missing()
        self.assertNotIn("add", [step for step, *_ in self.asked])
        self.assertEqual(files.read(work.MISSING), f"{packages.TPM}\n")

    def test_the_lists_are_read_again_before_ours_are_installed(self) -> None:
        deb = self.folder / "otr_2_all.deb"
        for newer, asked in (([], []), ([deb], ["refresh", "add"])):
            with self.subTest(newer), mock.patch.object(packages, "debs", lambda _, n=newer: n):
                self.asked.clear()
                with (
                    mock.patch.object(packages.device, "freerdp", lambda: packages.FREERDP_NEEDED),
                    mock.patch.object(packages.work, "reaches", lambda *_: True),
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(packages.carried(self.folder), 0)
                self.assertEqual([step for step, *_ in self.asked if step != "apt-mark"], asked)

    def test_nothing_missing_nothing_asked(self) -> None:
        packages.retry_missing()
        self.assertEqual(self.asked, [])

    def test_its_command(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(packages.main(["else"]), 2)
