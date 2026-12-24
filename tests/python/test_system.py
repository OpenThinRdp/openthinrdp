"""The files of the system around the programs: units, rules, the paths others know."""

import re
import unittest
from pathlib import Path

SRC = Path(__file__).parents[2]
OTR = SRC / "rootfs/opt/openthinrdp"
ETC = SRC / "rootfs/etc"


def unit(path: Path) -> list[tuple[str, str]]:
    """Its settings in order, a key more than once too."""
    text = path.read_text(encoding="utf-8").replace("\\\n", " ")
    return [(key.strip(), value.strip()) for key, _, value in (line.partition("=") for line in text.splitlines()) if _]


class Units(unittest.TestCase):
    def test_every_program_of_a_unit_is_there(self) -> None:
        for path in [*ETC.rglob("*.service"), *ETC.rglob("*.service.d/*.conf"), *ETC.rglob("*.rules")]:
            for command in re.findall(r"/opt/openthinrdp/([\w./-]+)(?: ([\w.]+))?", path.read_text(encoding="utf-8")):
                with self.subTest(path.name, command=command):
                    program, module = command
                    self.assertTrue((OTR / program).exists())
                    if program == "run":
                        there = OTR / "otr" / module.replace(".", "/")
                        self.assertTrue(there.with_suffix(".py").is_file() or (there / "__main__.py").is_file())

    def test_a_drop_in_never_hides_another(self) -> None:
        """systemd reads a name once, of the most specific folder: apt-daily.service.d before apt-.service.d."""
        shared = {path.name for path in ETC.glob("systemd/system/*-.*.d/*.conf")}
        own = {path.name for path in ETC.glob("systemd/system/*[!-].*.d/*.conf")}
        self.assertTrue(shared)
        self.assertFalse(shared & own)

    def test_the_clock_is_not_among_the_units_always_on(self) -> None:
        units = (OTR / "lib/units.sh").read_text(encoding="utf-8")
        self.assertNotRegex(units, r'OTR_UNITS_ON="[^"]*schedule')


class KnownToTheManager(unittest.TestCase):
    def test_vpn_says_it_takes_a_preshared_key(self) -> None:
        """Once: the manager looks for this line, "grep '^  psk)'", and every device was "too old" for the key."""
        self.assertRegex((OTR / "vpn.sh").read_text(encoding="utf-8"), r"(?m)^  psk\)")


if __name__ == "__main__":
    unittest.main()
