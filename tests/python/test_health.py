"""The hardware test and the diagnostics: what must never be in them."""

import os
import tarfile
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import fakes
from otr import paths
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
            self.assertEqual(tar.extractfile("summary.txt").read(), b"requested")  # type: ignore[union-attr]
        self.assertEqual((made.stat().st_mode & 0o777, self.folder.stat().st_mode & 0o777), (0o600, 0o700))
        self.assertEqual(sorted(self.folder.iterdir()), sorted([made, *old[:2]]))

    def test_one_that_cannot_be_written_leaves_nothing_behind(self) -> None:
        with mock.patch.object(tarfile.TarFile, "addfile", side_effect=OSError("full")):
            self.assertEqual(bundle.main(["requested"]), 1)
        self.assertEqual(list(self.folder.iterdir()), [])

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
