"""The hardware test and the diagnostics: what must never be in them."""

import io
import os
import tarfile
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import fakes
import places
from otr import conf, paths
from otr.health import bundle, selftest


class Hidden(unittest.TestCase):
    def test_secrets_of_the_diagnostics(self) -> None:
        text = bundle.redact(
            "  export WIFI_PSK=abc123\nKIOSK_URL=https://x.test/p?token=tok99&a=1&Key=kk88\nTITLE=plain\n"
        )
        for secret in ("abc123", "tok99", "kk88"):
            self.assertNotIn(secret, text)
        self.assertIn("a=1", text)
        self.assertIn("TITLE=plain", text)

    def test_passwords_in_freerdp_options_and_addresses(self) -> None:
        text = bundle.redact(
            "RDP_EXTRA=/p:pw1 /gp:pw2 /gateway:g:gw.test,u:ann,p:pw3 /f\n"
            "xfreerdp3 /v:pc /pth:pw4\nWEB_URL=https://ann:pw5@web.test/x proxy http://u:pw6@10.0.0.1:8080\n"
            "KIOSK_URL=https://web.test:8443/p:plain@x\n"
            'RDP_EXTRA=/p:"pw7 pw8" /w:9 /gp:\'pw10\' /pin:"pw11\nWEB_URL=https://ann:pw12@pw13@web.test/y\n'
        )
        for secret in (f"pw{n}" for n in range(1, 14)):
            self.assertNotIn(secret, text)
        for kept in ("u:ann", "/f", "/v:pc", "@web.test/x", "/w:9", "@web.test/y", "https://web.test:8443/p:plain@x"):
            self.assertIn(kept, text)

    def test_kernel_messages(self) -> None:
        said = [
            "disk 123e4567-e89b-12d3-a456-426614174000 at fe80::1c2:3d4 and 2001:db8:0:0:0:0:0:1",
            "error on thin-77 SN123",
            "error on thin-77 SN123",
            "mac 3c:52:82:aa:bb:cc from 10.1.2.3",
        ]
        self.assertEqual(
            selftest.anonymous(said, ["thin-77", "SN123", ""]),
            ["disk <uuid> at <ip> and <ip>", "error on <name> <name>", "mac <mac> from <ip>"],
        )


class Bundles(unittest.TestCase):
    """The file of the diagnostics: whose it is, how often, how many are kept."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name) / "diag"
        self.from_kiosk = False
        fakes.patch_all(
            self,
            (
                (paths, "STATE", self.folder.parent),
                (paths, "EVENTS", self.folder.parent / "events"),
                (bundle, "contents", lambda name, reason: {"summary.txt": reason}),
                (bundle, "started_by_kiosk", lambda: self.from_kiosk),
            ),
        )

    def made(self, reason: str, minutes_ago: float) -> Path:
        self.folder.mkdir(exist_ok=True)
        file = self.folder / f"a-{minutes_ago}-{reason}.tar.gz"
        file.touch()
        when = time.time() - minutes_ago * 60
        os.utime(file, (when, when))
        return file

    def test_whole_for_root_only_and_the_newest_three(self) -> None:
        old = [self.made("requested", n) for n in (10, 20, 30)]
        made = bundle.collect("requested")
        assert made
        with tarfile.open(made) as tar:
            # None would fail the test, as it must
            self.assertEqual(tar.extractfile("summary.txt").read(), b"requested")  # type: ignore[union-attr]
        self.assertEqual((made.stat().st_mode & 0o777, self.folder.stat().st_mode & 0o777), (0o600, 0o700))
        self.assertEqual(sorted(self.folder.iterdir()), sorted([made, *old[:2]]))

    def test_one_that_cannot_be_written_leaves_nothing_behind(self) -> None:
        with mock.patch.object(tarfile.TarFile, "addfile", side_effect=OSError("full")):
            self.assertEqual(bundle.main(["requested"]), 1)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_the_file_made_is_said_to_who_asked(self) -> None:
        with mock.patch("sys.stdout", new_callable=io.StringIO) as said:
            bundle.main(["requested"])
        self.assertEqual(said.getvalue(), f"{next(self.folder.iterdir())}\n")

    def test_not_again_so_soon(self) -> None:
        for reason, from_kiosk, minutes_ago, again in (
            ("watchdog", False, 59.9, False),
            ("watchdog", False, 60.5, True),
            ("power-off", False, 59.9, False),
            ("power-off", False, 60.5, True),
            ("device", True, 0.9, False),
            ("device", True, 1.5, True),
            ("device", False, 0, True),
            ("requested", False, 0, True),
        ):
            with self.subTest(reason=reason, from_kiosk=from_kiosk, minutes_ago=minutes_ago):
                for left in self.folder.glob("*"):
                    left.unlink()
                self.from_kiosk = from_kiosk
                self.made(reason, minutes_ago)
                self.assertEqual(bundle.collect(reason) is not None, again)

    def test_the_kiosk_gives_only_its_two_reasons(self) -> None:
        for given, from_kiosk, reason in (
            ("requested", True, "device"),
            ("watchdog", True, "watchdog"),
            ("device", True, "device"),
            ("power-off", True, "device"),
            ("power-off", False, "power-off"),
            ("../x", False, "requested"),
            ("", False, "requested"),
        ):
            with self.subTest(given=given, from_kiosk=from_kiosk):
                self.from_kiosk = from_kiosk
                with mock.patch.object(bundle, "collect", return_value=None) as collect:
                    self.assertEqual(bundle.main([given] if given else []), 0)
                collect.assert_called_once_with(reason)


class Firmware(unittest.TestCase):
    def test_what_is_only_tried_first_is_not_missing(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            here = Path(folder)
            (here / "cirrus").mkdir()
            for name in (
                "iwlwifi-8265-36.ucode",
                "cirrus/cs35l41-dsp1-spk-prot-103c8973.bin",
                "cirrus/cs35l41-dsp1-spk-prot-103c8973.wmfw.zst",
            ):
                (here / name).touch()
            for name in (
                "iwl-debug-yoyo.bin",
                "iwlwifi-8265-46.ucode",
                "cirrus/cs35l41-dsp1-spk-prot-103c8973-l0.bin",
                "cirrus/cs35l41-dsp1-spk-prot-103c8973-r0.wmfw",
                "cirrus/cs35l41-dsp1-spk-prot-103c8973.bincfg",
            ):
                self.assertTrue(selftest.fw_optional(name, here), name)
            for name in (
                "iwlwifi-8000C-22.ucode",
                "cirrus/cs35l41-dsp1-spk-prot-103c8999-l0.bin",
                "i915/kbl_dmc_ver1_04.bin",
            ):
                self.assertFalse(selftest.fw_optional(name, here), name)
            log = (
                "x: firmware: failed to load iwlwifi-8265-46.ucode (-2)\n"
                "i915: Direct firmware load for i915/kbl.bin failed with error -2\n"
            )
            self.assertEqual(
                selftest.missing_firmware(log, here), ["firmware load for i915/kbl.bin failed with error -2"]
            )


class Contents(fakes.Device):
    """What goes into the diagnostics, with stand-ins for the commands of the system."""

    def setUp(self) -> None:
        super().setUp()
        self.live = False
        self.commands: list[tuple[str, ...]] = []
        for owner, name, value in (
            *places.under(self.folder, paths, LOG="log", STATUS="status", CONF="conf", SITE="site", KIOSK_RUN="kiosk"),
            (bundle.net, "RECORD", self.folder / "network"),
            (bundle.net, "nameservers", lambda: ["192.0.2.53", "192.0.2.54"]),
            (bundle.shell, "output", self.output),
            (bundle.hardware, "live", lambda: self.live),
            (bundle.device, "version", lambda: "9"),
            (bundle.device, "freerdp", lambda: "3~udp"),
        ):
            self.patch(owner, name, value)
        for folder in ("log/", "update", "kiosk"):
            (self.folder / folder).mkdir(exist_ok=True)

    def output(self, *command: str) -> str:
        self.commands.append(command)
        if command[0] == "ss":
            return "".join(f"tcp {n}\n" for n in range(60))
        return f"<{' '.join(command)}>\n"

    def contents(self) -> dict[str, str]:
        return bundle.contents("thin", "requested")

    def test_the_summary(self) -> None:
        said = self.contents()["summary.txt"].splitlines()
        self.assertEqual(said[1], "OpenThinRDP 9, update installed: none")
        self.assertEqual(said[2], "FreeRDP 3~udp")
        self.assertTrue(said[-1] == "Installed" and said[0].endswith("reason: requested"))
        self.live = True
        (self.folder / "update-version").write_text("10\n")
        said = self.contents()["summary.txt"].splitlines()
        self.assertEqual((said[1], said[-1]), ("OpenThinRDP 9, update installed: 10", "Live system"))

    def test_the_files_that_are_there_and_no_empty_ones(self) -> None:
        bare = set(self.contents())
        (self.folder / "events").write_text("an event\n")
        for name in ("session-hang.log", "last-session.log"):
            (self.folder / "log" / name).write_text(f"{name}\n")
        (self.folder / "update/status").write_text("up to date\n")
        (self.folder / "status").write_text("fine\n")
        (self.folder / "kiosk" / paths.SESSION_LOG).write_text("now\n")
        for number in range(3):
            log = self.folder / f"log/update-{number}.log"
            log.write_text(f"update {number}\n" + "x" * 600_000)
            os.utime(log, (number + 1,) * 2)
        found = self.contents()
        new = {"events", "session-hang.log", "last-session.log", "status", "kiosk-session-now.log"}
        self.assertEqual(set(found) - bare, new | {"update-1.log", "update-2.log"})
        self.assertEqual(len(found["update-2.log"]), 500_000)
        self.assertEqual(found["kiosk-session-now.log"], "now\n")

    def test_the_network_the_system_and_the_settings_without_secrets(self) -> None:
        (self.folder / "conf").write_text("TITLE=a\nWIFI_PSK=hidden1\n")
        (self.folder / "central-common.conf").write_text("NTP=b\n")
        found = self.contents()
        network = found["network.txt"]
        for line in ("<ip -br addr>", "<ip route>", "192.0.2.53 192.0.2.54", "not switched", "tcp 49\n"):
            self.assertIn(line, network)
        self.assertNotIn("tcp 50\n", network)
        self.assertIn("<lspci -nn>", found["system.txt"])
        self.assertNotIn("hidden1", found["settings.txt"])
        self.assertIn("central-common.conf\nNTP=b", found["settings.txt"])
        self.assertNotIn("/site", found["settings.txt"])
        (self.folder / "network").write_text("new 9\n")
        self.assertIn("== networkd\nnew 9\n", self.contents()["network.txt"])
        for name in ("journal-this-start.txt", "journal-previous-start.txt", "kernel.txt"):
            self.assertIn("journalctl", found[name])

    def test_only_the_end_of_a_long_file(self) -> None:
        file = self.folder / "long"
        file.write_bytes(b"a" * 10 + b"b" * 5)
        self.assertEqual((bundle.tail(file, 5), bundle.tail(file, 100)), ("bbbbb", "a" * 10 + "bbbbb"))
        self.assertEqual(bundle.tail(self.folder / "absent"), "")


class LongLines(unittest.TestCase):
    """A log the kiosk writes can hold a line of any length, and root reads it: no pattern may take the square of it."""

    def test_the_secret_after_a_very_long_word_is_still_removed(self) -> None:
        self.assertNotIn("pw1", bundle.redact("x" * 200_000 + " http://ann:pw1@web.test/"))

    def test_no_line_takes_long(self) -> None:
        started = time.monotonic()
        for piece in ("x", "PASSWORD", " ", "/gateway:", "/gateway:p", "/p:", "://", "://a:", "?key", "&key="):
            bundle.redact(piece * (300_000 // len(piece)))
            self.assertLess(time.monotonic() - started, 20, piece)


class Selftest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = places.folder_of(self)
        fakes.patch_all(self, ((paths, "LOG", self.folder), (paths, "EVENTS", self.folder / "events")))

    def only(self, *real: str) -> "selftest.Report":
        """A run with the steps REAL alone, the others doing nothing."""
        every = ("system", "the_hardware", "graphics", "firmware", "network", "sound_and_usb", "remote_desktop")
        fakes.patch_all(self, tuple((selftest, name, lambda *_: False) for name in every if name not in real))
        return selftest.run()

    def test_the_report_alone_on_its_output(self) -> None:
        with (
            mock.patch.object(selftest.device, "freerdp", return_value="3.0.0"),
            mock.patch.object(selftest.device, "installed", return_value=True),
            mock.patch("sys.stdout", new_callable=io.StringIO) as said,
        ):
            report = self.only("system")
        self.assertEqual(said.getvalue(), "")
        self.assertIn("3.0.0, not the one this version needs", "".join(report.lines))

    def test_a_device_of_2_gb_whose_graphics_keep_a_part_passes(self) -> None:
        for kib, level in ((1_500_000, "OK"), (1_782_000, "OK"), (990_000, "FAIL")):
            with self.subTest(kib), mock.patch.object(selftest.hardware, "memory", return_value={"MemTotal": kib}):
                said = next(line for line in self.only("the_hardware").lines if "**Memory**" in line)
                self.assertIn(f"`{level:<4}`", said)

    def test_the_last_report_sent_whatever_is_said_after_it(self) -> None:
        for log, sent in (
            ("x sent to //f\ny diag/a not taken: gone\n", True),
            ("x sent to //f\ny ERROR: management folder //f not reachable\n", False),
            ("x sent to //f\ny ERROR: the status not written in //f\n", False),
            ("x no credentials in /c: status only here\n", False),
        ):
            with self.subTest(log):
                (self.folder / "report.log").write_text(log)
                with mock.patch.object(conf.Layers, "get", lambda _, key: "//f" if key == "MGMT_SHARE" else ""):
                    lines = "".join(self.only("remote_desktop").lines)
                self.assertEqual("the last report was sent" in lines, sent)

    def test_what_a_power_cut_left_of_a_bundle_goes(self) -> None:
        with mock.patch.object(paths, "STATE", self.folder), mock.patch.object(bundle, "contents", lambda *_: {}):
            (self.folder / "diag").mkdir()
            left, being_made = self.folder / "diag/a.tar.gz.part", self.folder / "diag/b.tar.gz.part"
            left.touch()
            being_made.touch()
            os.utime(left, (1, 1))
            bundle.collect("requested")
        self.assertEqual((left.exists(), being_made.exists()), (False, True))
