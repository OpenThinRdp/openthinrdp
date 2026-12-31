"""The packages of the device, with the real apt and a mirror of small packages."""

import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import debs
import places
from otr import apt, disk, need, security_updates, shell


class Packages(debs.Mirror):
    def setUp(self) -> None:
        super().setUp()
        self.said: list[str] = []
        for target, name, value in (
            (apt, "UPDATED", self.folder / "updated"),
            (apt, "DAILY", self.folder / "daily"),
            (need, "LOCK", self.folder / "lock"),
            (need, "WAIT", 0),
            (need.events, "event", self.said.append),
            (need.paths, "LOG", self.folder),
            (security_updates, "SAID", self.folder / "said"),
        ):
            self.replace(mock.patch.object(target, name, value))

    def has(self, *names: str) -> bool:
        return set(names) <= apt.installed().keys()

    def refused(self, *arguments: str, **more: Any) -> str:
        with self.assertRaises(apt.Refused) as why:
            apt.add(*arguments, **more)
        return str(why.exception)

    def test_installed_is_neither_removed_nor_half_way(self) -> None:
        """A part removed with its settings left behind is not installed: it has to come back."""
        deb = self.deb("otrtest-vpn", settings=True)
        debs.dpkg("-i", deb)
        self.assertEqual(apt.installed("otrtest-*"), {"otrtest-vpn": "1"})
        debs.dpkg("-r", "otrtest-vpn")
        self.assertEqual(apt.installed("otrtest-*"), {})
        debs.dpkg("--unpack", deb)
        self.assertEqual(apt.installed("otrtest-*"), {})
        self.assertTrue(apt.finish())
        self.assertTrue(self.has("otrtest-vpn"))

    def test_a_part_is_installed_at_its_first_use(self) -> None:
        self.deb("otrtest-vpn", settings=True)
        self.replace(mock.patch.dict(need.PARTS, {"openvpn": ("otrtest-vpn",)}))
        self.assertEqual(need.main(["openvpn", "check"]), 1)
        self.assertEqual(need.main(["openvpn"]), 0)
        self.assertEqual(need.main(["openvpn", "check"]), 0)
        self.assertEqual(self.said, ["installing openvpn (first use): otrtest-vpn", "openvpn installed"])
        debs.dpkg("-r", "otrtest-vpn")
        self.assertEqual(need.main(["openvpn"]), 0)
        self.assertTrue(self.has("otrtest-vpn"))
        with mock.patch("sys.stderr"):
            self.assertEqual(need.main(["fax"]), 2)

    def test_a_part_that_cannot_be_installed_says_why(self) -> None:
        self.deb("otrtest-vpn", Depends="otrtest-none")
        self.deb("otrtest-bad", files=["proc/otrtest"])  # dpkg cannot write there
        self.replace(mock.patch.dict(need.PARTS, {"openvpn": ("otrtest-vpn",), "wireguard": ("otrtest-bad",)}))
        self.assertEqual(need.main(["openvpn"]), 1)
        self.assertIn("could not be installed: apt refuses to install it", self.said[-1])
        self.assertEqual(need.main(["wireguard"]), 1)
        self.assertIn("wireguard could not be installed: E: ", self.said[-1])
        self.assertIn("otrtest-bad", (self.folder / "need-wireguard.log").read_text())

    def test_an_apt_already_running_is_waited_for(self) -> None:
        self.deb("otrtest-one")
        apt.refresh()
        # the lock as another apt holds it (Debian's security updates at the first start)
        held = (
            "import fcntl, time; f = open('/var/lib/dpkg/lock-frontend', 'a'); fcntl.lockf(f, fcntl.LOCK_EX)\n"
            "print(flush=True); time.sleep(3)"
        )
        with subprocess.Popen([sys.executable, "-c", held], stdout=subprocess.PIPE) as other:
            assert other.stdout
            other.stdout.readline()
            apt.add("otrtest-one")
        self.assertTrue(self.has("otrtest-one"))

    def test_another_fetching_the_lists_is_waited_for(self) -> None:
        """As at a start, when the lists are fetched in the background: apt-get does not wait for their lock."""
        self.deb("otrtest-one")
        held = (
            f"import fcntl, time; f = open('{self.folder}/lists/lock', 'a'); fcntl.lockf(f, fcntl.LOCK_EX)\n"
            "print(flush=True); time.sleep(3)"
        )
        with subprocess.Popen([sys.executable, "-c", held], stdout=subprocess.PIPE) as other:
            assert other.stdout
            other.stdout.readline()
            with mock.patch.object(apt, "LISTS_PAUSE", 0.2):
                self.assertTrue(apt.refresh(now=True))
        apt.add("otrtest-one")
        self.assertTrue(self.has("otrtest-one"))

    def test_cost_measures_and_installs_nothing(self) -> None:
        deb = self.deb("otrtest-big", Installed_Size="5000")
        apt.refresh()
        self.assertEqual(apt.cost("install", "otrtest-big"), 5000)
        self.assertEqual(apt.cost("install", str(deb)), 5000)
        self.assertFalse(self.has("otrtest-big"))
        apt.add("otrtest-big")
        self.assertEqual(apt.cost("install", "otrtest-big"), 0)
        self.deb("otrtest-big", "2", Installed_Size="5100")
        apt.refresh(now=True)
        self.assertEqual(apt.cost("install", "otrtest-big"), 100)
        with self.assertRaises(apt.Refused):
            apt.cost("install", "otrtest-none")

    def test_no_room_nothing_installed(self) -> None:
        self.deb("otrtest-big")
        apt.refresh()
        with mock.patch.object(disk, "RESERVE", 10**9):
            self.assertRegex(self.refused("otrtest-big"), r"^not enough room on the disk: \d+ MB free, \d+ MB needed$")
        self.assertFalse(self.has("otrtest-big"))

    def test_security_updates_wait_for_room(self) -> None:
        debs.dpkg("-i", self.deb("otrtest-old"))
        self.deb("otrtest-old", "2")
        apt.refresh(now=True)
        with mock.patch.object(security_updates, "once") as once:
            self.assertEqual(security_updates.main(), 0)
            with mock.patch.object(disk, "RESERVE", 10**9):
                self.assertEqual(security_updates.main(), 1)
        self.assertEqual([call.args[1] for call in once.call_args_list], ["", "no room"])
        self.assertRegex(once.call_args.args[2], "^Debian security updates wait: not enough room")

    def test_remove_takes_nothing_else(self) -> None:
        self.deb("otrtest-lib")
        self.deb("otrtest-app", Depends="otrtest-lib")
        self.deb("otrtest-app-data", Depends="otrtest-app")
        apt.refresh()
        apt.add("otrtest-app-data")
        with self.assertRaisesRegex(apt.Refused, "apt would take otrtest-app-data with them"):
            apt.remove("otrtest-app")
        self.assertTrue(self.has("otrtest-app"))
        before = apt.orphans()
        apt.remove("otrtest-app", "otrtest-none", also="otrtest-app-")
        self.assertFalse(self.has("otrtest-app") or self.has("otrtest-app-data"))
        self.assertTrue(self.has("otrtest-lib"))
        apt.sweep(before | {"otrtest-lib"})  # it was there without use before
        self.assertTrue(self.has("otrtest-lib"))
        apt.sweep(before)
        self.assertFalse(self.has("otrtest-lib"))

    def test_the_lists_are_fetched_every_six_hours(self) -> None:
        self.deb("otrtest-one")
        self.assertTrue(apt.refresh())
        self.deb("otrtest-two")
        self.assertTrue(apt.refresh())
        self.assertIn("no such package", self.refused("otrtest-two"))
        old = time.time() - 7 * 3600
        os.utime(apt.UPDATED, (old, old))
        apt.refresh()
        apt.add("otrtest-two")
        self.assertTrue(self.has("otrtest-two"))
        os.utime(apt.UPDATED, (old, old))
        Path(apt.DAILY).touch()  # Debian's own job did it
        with mock.patch.object(apt, "_apt", side_effect=AssertionError):
            self.assertTrue(apt.refresh())


class NoAnswer(unittest.TestCase):
    """dpkg and apt stood in for by programs that fail or hang: that is never "nothing"."""

    def setUp(self) -> None:
        self.dir = places.folder_of(self)
        self.program = places.programs(self, self.dir, os.environ["PATH"])

    def test_dpkg_that_does_not_answer(self) -> None:
        self.program("dpkg-query", "exit 2")
        for ask in (apt.installed, apt.removed, lambda: apt.remove("tailscale")):
            self.assertRaisesRegex(apt.Refused, "did not answer", ask)
        self.program("dpkg-query", "exit 1")  # no package matches
        self.assertEqual((apt.installed(), apt.removed()), ({}, []))

    def test_apt_that_has_no_plan(self) -> None:
        self.program("apt-get", "exit 100")
        for ask in (apt.orphans, lambda: apt.added("x"), lambda: apt.cost("upgrade")):
            self.assertRaisesRegex(apt.Refused, "apt refuses", ask)

    def test_apt_that_hangs_is_left(self) -> None:
        self.program("apt-get", "exec sleep 30")
        with mock.patch.object(shell, "LONGEST", 1):
            self.assertRaisesRegex(apt.Refused, "did not finish", apt.orphans)

    def test_an_install_is_never_stopped_half_way(self) -> None:
        slow = f"*install*) sleep 2; touch {self.dir}/done ;;"
        self.program("apt-get", f'case "$*" in *"-s "*) exit 0 ;; {slow} esac')
        with mock.patch.object(shell, "LONGEST", 1), mock.patch.object(shell, "MOST", 1):
            apt.add("otrtest-slow")
        self.assertTrue((self.dir / "done").exists())

    def test_text_goes_in_and_out_byte_for_byte_errors_among_it_when_asked(self) -> None:
        text = "a\r\nb\udcff\n"
        self.assertEqual(shell.run("cat", stdin=text).stdout, text)
        done = shell.run("sh", "-c", "echo one; echo two >&2", merged=True)
        self.assertEqual(done.stdout, "one\ntwo\n")
        self.assertEqual(shell.run("sleep", "3", timeout=0.1).returncode, shell.TOO_LONG)
