"""Why a computer cannot be reached, with the name, the port, the route and ARP stood in for."""

import subprocess
import unittest
from unittest import mock

from otr.net import why


class Diag(unittest.TestCase):
    def test_words(self) -> None:
        for name, knocked, route, neighbour, word in (
            ("answers", "open", "", "", "rdp-answers"),
            ("refused", "refused", "", "", "rdp-off"),
            ("through a router", "silent", "10.0.0.9 via 10.0.0.1", "", "far"),
            ("here by ARP", "silent", "10.0.0.9 dev en0", "10.0.0.9 lladdr aa REACHABLE", "rdp-off"),
            ("nobody", "silent", "10.0.0.9 dev en0", "10.0.0.9 FAILED", "off"),
        ):

            def run(*command: str, **_: object) -> subprocess.CompletedProcess[str]:
                return subprocess.CompletedProcess(command, 0, route if command[2] == "get" else neighbour, "")

            with (
                self.subTest(name),
                mock.patch.object(why, "knock", return_value=knocked),
                mock.patch.object(why, "run", run),
                mock.patch.object(why.time, "sleep"),
                mock.patch.object(why.shutil, "which", return_value=None),
            ):
                self.assertEqual(why.diag("10.0.0.9", 3389), word)

    def test_a_name_that_is_not_found(self) -> None:
        with mock.patch.object(why.socket, "getaddrinfo", side_effect=OSError):
            self.assertEqual(why.diag("nobody.example.test", 3389), "name")


if __name__ == "__main__":
    unittest.main()
