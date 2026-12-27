"""The names the manager, the units and the old documents call: each one hands its arguments to its own module."""

import unittest
from pathlib import Path

HOME = Path(__file__).resolve().parents[2] / "rootfs/opt/openthinrdp"
WRAPPERS = {
    "bt.sh": "bluetooth",
    "diag-bundle.sh": "health.bundle",
    "dot1x.sh": "net.dot1x",
    "remember.sh": "remember",
    "remote-screen.sh": "remote_screen",
    "save-config.sh": "settings.save",
    "selftest.sh": "health.selftest",
    "share-test.sh": "report.probe",
    "signin-key.sh": "signin",
    "site-key.sh": "site_key",
    "usb-stick.sh": "usb.stick",
    "vpn.sh": "net.vpn",
    "wifi.sh": "net.wifi_page",
}


class Wrappers(unittest.TestCase):
    """That the module is there is in test_system; here, that it is the right one."""

    def test_each_runs_its_module_with_what_it_was_given(self) -> None:
        for name, module in WRAPPERS.items():
            last = (HOME / name).read_text().splitlines()[-1]
            self.assertEqual(last, f'exec /opt/openthinrdp/run {module} "$@"', name)


if __name__ == "__main__":
    unittest.main()
