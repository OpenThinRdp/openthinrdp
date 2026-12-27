"""The files of the system around the programs: units, rules, the paths others know."""

import asyncio
import re
import subprocess
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

from otr import shell

SRC = Path(__file__).parents[2]
OTR = SRC / "rootfs/opt/openthinrdp"
ETC = SRC / "rootfs/etc"


def unit(path: Path) -> list[tuple[str, str]]:
    """Its settings in order, a key more than once too."""
    text = path.read_text(encoding="utf-8").replace("\\\n", " ")
    return [(key.strip(), value.strip()) for key, _, value in (line.partition("=") for line in text.splitlines()) if _]


def is_module(name: str) -> bool:
    there = OTR / "otr" / name.replace(".", "/")
    return there.with_suffix(".py").is_file() or (there / "__main__.py").is_file()


class Programs(unittest.TestCase):
    def test_a_program_that_hangs_is_not_waited_for_for_ever(self) -> None:
        with mock.patch.object(shell.subprocess, "run", return_value=mock.Mock(stdout=b"")) as ran:
            shell.output("true")
            asyncio.run(shell.answer("true"))
        self.assertEqual([call.kwargs["timeout"] for call in ran.call_args_list], [shell.LONGEST] * 2)


def _started_by_units() -> Iterator[tuple[str, tuple[str, str]]]:
    """The unit or rule, and each of our programs it starts with its first word."""
    for path in [*ETC.rglob("*.service"), *ETC.rglob("*.service.d/*.conf"), *ETC.rglob("*.rules")]:
        for command in re.findall(r"/opt/openthinrdp/([\w./-]+)(?: ([\w.]+))?", path.read_text(encoding="utf-8")):
            yield path.name, command


class Units(unittest.TestCase):
    def test_every_program_of_a_unit_is_there(self) -> None:
        for name, command in _started_by_units():
            with self.subTest(name, command=command):
                program, module = command
                self.assertTrue((OTR / program).exists())
                if program == "run":
                    self.assertTrue(is_module(module), module)

    def test_a_drop_in_never_hides_another(self) -> None:
        """systemd reads a name once, of the most specific folder: apt-daily.service.d before apt-.service.d."""
        shared = {path.name for path in ETC.glob("systemd/system/*-.*.d/*.conf")}
        own = {path.name for path in ETC.glob("systemd/system/*[!-].*.d/*.conf")}
        self.assertTrue(shared)
        self.assertFalse(shared & own)

    def test_waiting_for_the_network_to_be_up_asks_for_it(self) -> None:
        """After= alone orders nothing when no other unit wants the target."""
        for path in ETC.rglob("*.service"):
            said = unit(path)
            if any(key == "After" and "network-online.target" in value for key, value in said):
                with self.subTest(path.name):
                    self.assertIn(("Wants", "network-online.target"), said)

    def test_the_clock_is_not_among_the_units_always_on(self) -> None:
        said = subprocess.run(
            ["bash", "-c", '. "$1" && echo "${OTR_UNITS_ON[@]}"', "-", str(OTR / "lib/units.sh")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertIn("openthinrdp-firewall.service", said.stdout.split())
        self.assertNotIn("schedule", said.stdout)


class KnownToTheManager(unittest.TestCase):
    def test_every_program_others_run_by_its_path_is_there(self) -> None:
        """The managers in use (over SSH) and the kiosk of before 0.5.0 (sudo, until its last session is over)."""
        manager = ("dot1x", "remote-screen", "signin-key", "site-key", "usb-stick", "vpn")
        kiosk_of_before = ("bt", "diag-bundle", "remember", "save-config", "selftest", "share-test", "wifi")
        for name in (*manager, *kiosk_of_before):
            with self.subTest(name):
                said = (OTR / f"{name}.sh").read_text(encoding="utf-8")
                run = re.search(r"(?m)^exec /opt/openthinrdp/run (\S+) \"\$@\"$", said)
                self.assertTrue(run and is_module(run[1]), said)

    def test_vpn_says_it_takes_a_preshared_key(self) -> None:
        """The managers in use look for this line, "grep '^  psk)'": without it a device is "too old" for the key."""
        self.assertRegex((OTR / "vpn.sh").read_text(encoding="utf-8"), r"(?m)^  psk\)")


if __name__ == "__main__":
    unittest.main()
