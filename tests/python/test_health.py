"""The hardware test and the diagnostics: what must never be in them."""

import tempfile
import unittest
from pathlib import Path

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
