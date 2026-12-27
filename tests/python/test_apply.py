"""The settings put on the system: each step writes what changed and nothing else; the commands stood in for."""

import fcntl
import pwd
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import fakes
from otr import apply, events, files, paths, stats
from otr.kiosk import keyboard
from fakes import layers


class Steps(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.ran: list[str] = []
        self.said: list[str] = []
        self.enabled: set[str] = set()
        fakes.patch_all(
            self,
            (
                (apply, "ETC", self.dir),
                (paths, "ZONES", self.dir / "zones"),
                (apply.shell, "succeeds", self.succeeds),
                (apply.shell, "output", self.output),
                (apply.events, "event", self.said.append),
            ),
        )

    def succeeds(self, *command: object) -> bool:
        line = " ".join(str(word) for word in command)
        self.ran.append(line)
        return "is-active" not in line or command[-1] in self.enabled

    def output(self, *command: str) -> str:
        return "enabled\n" if command[-1] in self.enabled else "disabled\n"

    def run_of(self, now: bool = False, **given: str) -> apply.Run:
        self.ran.clear()
        return apply.Run(layers(**given), now)

    def test_units_are_touched_only_when_not_so_yet(self) -> None:
        self.enabled = {"on"}
        apply.want(True, "on")
        apply.want(False, "off")
        self.assertEqual([line for line in self.ran if " is-" not in line], [])
        apply.want(True, "off")
        self.assertEqual(self.ran[-3::2], ["systemctl enable off", "systemctl start --no-block off"])

    def test_the_cable_is_watched_with_a_fixed_address_on_networkd_alone(self) -> None:
        for mode, moved, wanted in (("static", True, True), ("dhcp", True, False), ("static", False, False)):
            with (
                self.subTest(mode=mode, moved=moved),
                mock.patch.object(apply.network_apply, "apply"),
                mock.patch.object(apply.network_apply, "switched", return_value=moved),
                mock.patch.object(apply.shell, "apart", return_value=True),
                mock.patch.object(apply, "want") as want,
            ):
                apply.network(self.run_of(NETMODE=mode))
            want.assert_called_once_with(wanted, "openthinrdp-cable.path")

    def test_written_only_when_changed(self) -> None:
        for name, step, settings, file, text, then in (
            (
                "time servers",
                apply.time_servers,
                {"NTP": "ntp.example"},
                "systemd/timesyncd.conf.d/openthinrdp.conf",
                "[Time]\nNTP=ntp.example\nFallbackNTP=\n",
                "systemctl restart systemd-timesyncd",
            ),
            (
                "report interval",
                apply.report_interval,
                {"REPORT_INTERVAL": "99"},
                "systemd/system/openthinrdp-report.timer.d/interval.conf",
                "[Timer]\nOnUnitActiveSec=\nOnUnitActiveSec=5min\n",
                "systemctl restart openthinrdp-report.timer",
            ),
        ):
            with self.subTest(name):
                step(self.run_of(now=True, **settings))
                self.assertEqual((self.dir / file).read_text(), text)
                self.assertIn(then, self.ran)
                step(self.run_of(now=True, **settings))
                self.assertEqual(self.ran, [])

    def test_a_time_zone_that_cannot_be_put_leaves_the_one_before(self) -> None:
        (self.dir / "zones").mkdir()
        (self.dir / "zones/UTC").write_text("")
        (self.dir / "localtime").symlink_to("before")
        full = OSError(28, "No space left on device")
        with mock.patch.object(Path, "symlink_to", side_effect=full), self.assertRaises(OSError):
            apply.time_zone(self.run_of(TIMEZONE="UTC"))
        self.assertEqual((self.dir / "localtime").readlink(), Path("before"))

    def test_the_name_of_the_zone_is_written_before_the_link(self) -> None:
        (self.dir / "zones").mkdir()
        (self.dir / "zones/UTC").write_text("")
        full = OSError(28, "No space left on device")
        with mock.patch.object(Path, "symlink_to", side_effect=full), self.assertRaises(OSError):
            apply.time_zone(self.run_of(TIMEZONE="UTC"))
        self.assertEqual((self.dir / "timezone").read_text(), "UTC\n")

    def test_time_zone(self) -> None:
        (self.dir / "zones/Europe").mkdir(parents=True)
        (self.dir / "zones/Europe/Rome").write_text("")
        apply.time_zone(self.run_of(TIMEZONE="Nowhere/None"))
        self.assertFalse((self.dir / "localtime").is_symlink())
        apply.time_zone(self.run_of(now=True, TIMEZONE="Europe/Rome"))
        self.assertEqual((self.dir / "localtime").readlink(), self.dir / "zones/Europe/Rome")
        self.assertEqual((self.dir / "timezone").read_text(), "Europe/Rome\n")
        self.assertEqual(self.ran, [f"{paths.HOME / 'run'} schedule alarm"])
        apply.time_zone(self.run_of(now=True, TIMEZONE="Europe/Rome"))
        self.assertEqual((self.ran, self.said), ([], ["time zone: Europe/Rome"]))

    def test_the_clock_is_looked_at_only_with_hours_or_jobs(self) -> None:
        with mock.patch.object(apply.jobs, "FILE", self.dir / "jobs.conf"):
            for name, settings, jobs, on in (
                ("nothing", {}, False, False),
                ("power on", {"POWER_ON_TIME": "07:00"}, False, True),
                ("power off", {"POWER_OFF_TIME": "19:00"}, False, True),
                ("a job of the manager", {}, True, True),
            ):
                with self.subTest(name):
                    apply.jobs.FILE.touch() if jobs else apply.jobs.FILE.unlink(missing_ok=True)
                    self.enabled = set() if on else {"openthinrdp-schedule.timer"}
                    apply.by_the_clock(self.run_of(**settings))
                    self.assertIn(f"systemctl {'enable' if on else 'disable'} openthinrdp-schedule.timer", self.ran)

    def test_keyboard(self) -> None:
        for name, settings, layout in (
            ("of the language", {"LANGUAGE": "fr"}, "fr"),
            ("another language", {"LANGUAGE": "nl"}, "us"),
            ("set", {"LANGUAGE": "fr", "KEYBOARD": "ch"}, "ch"),
            ("nothing", {}, "us"),
        ):
            with self.subTest(name):
                run = self.run_of(**settings)
                self.assertEqual(keyboard.wanted(run.settings), layout)
                apply.keyboard_layout(run)
                self.assertIn(f'XKBLAYOUT="{layout}"', (self.dir / "default/keyboard").read_text())

    def test_usb_rules(self) -> None:
        run = self.run_of(USB_MODE="all", USB_REDIRECT='abcd:0001 1234:00"x 5678:0002",RUN+="/tmp/x"')
        rules = apply.usb_rules(run.settings)
        self.assertIn('ATTRS{idVendor}=="abcd", ATTRS{idProduct}=="0001", ENV{PCSCLITE_IGNORE}="1"', rules)
        for left_out in ("RUN", "1234", "5678"):
            self.assertNotIn(left_out, rules)
        self.assertEqual(len(self.said), 2)
        disks = apply.usb_rules(self.run_of(USB_MODE="disks").settings)
        self.assertNotIn('SUBSYSTEM=="usb", ENV{PCSCLITE_IGNORE}', disks)

    def test_ssh(self) -> None:
        no_keys = mock.patch.object(apply.vault, "host_keys", lambda create: False)
        with mock.patch.object(paths, "ETC", self.dir), no_keys:
            (self.dir / "authorized_keys").write_text("ssh-ed25519 AAAA a\n")
            apply.ssh(self.run_of(SSH="on", SSH_PQ_ONLY="on"))
            config = self.dir / "ssh/sshd_config.d/openthinrdp.conf"
            self.assertIn(apply.PQ_ONLY, config.read_text())
            self.assertIn("systemctl try-reload-or-restart ssh", self.ran)
            apply.ssh(self.run_of(SSH="off"))
            self.assertNotIn("KexAlgorithms", config.read_text())
            self.assertNotIn("systemctl try-reload-or-restart ssh", self.ran)

    def test_a_kiosk_account_without_a_password_is_locked(self) -> None:
        for status, locked in (("kiosk NP 2026-01-01", True), ("kiosk L 2026-01-01", False), ("", False)):
            with self.subTest(status), mock.patch.object(apply.shell, "output", lambda *_, said=status: said):
                apply.kiosk_account(self.run_of())
                self.assertEqual("passwd -l kiosk" in self.ran, locked)
        self.assertIn("could not be seen", self.said[-1])

    def test_the_security_updates_of_debian_follow_their_key(self) -> None:
        for given, figure, verb in (({}, '"1";', "enable"), ({"SECURITY_UPDATES": "off"}, '"0";', "disable")):
            self.enabled = set() if verb == "enable" else {"apt-daily.timer", "apt-daily-upgrade.timer"}
            with self.subTest(verb), mock.patch.object(apply.shutil, "which", return_value="/usr/bin/x"):
                apply.security_updates(self.run_of(**given))
                text = (self.dir / "apt/apt.conf.d/20auto-upgrades").read_text()
                self.assertEqual(text.count(figure), 2)
                for timer in ("apt-daily.timer", "apt-daily-upgrade.timer"):
                    self.assertIn(f"systemctl {verb} {timer}", self.ran)

    def test_new_usb_rules_let_go_of_what_windows_gets_now(self) -> None:
        with mock.patch.object(apply.mount, "unmount_passed") as unmount:
            apply.usb(self.run_of(USB_MODE="all"))
            self.assertEqual(unmount.call_count, 1)
            apply.usb(self.run_of(USB_MODE="all"))  # nothing changed
            self.assertEqual(unmount.call_count, 1)

    def test_a_pin_that_came_in_a_file_is_moved_and_the_authorities_installed(self) -> None:
        with (
            mock.patch.object(apply.device, "APPLY_LOCK", self.dir / "lock"),
            mock.patch.object(apply.device, "APPLYING", self.dir / "applying"),
            mock.patch.object(apply.pin, "migrate") as migrate,
            mock.patch.object(apply.authorities, "install") as install,
            mock.patch.object(apply.steps, "each") as each,
        ):
            self.assertEqual(apply.main(["boot"]), 0)
            apply.certificates(self.run_of())
        self.assertEqual((migrate.call_count, install.call_count), (1, 1))
        self.assertIn(apply.certificates, each.call_args.args[1])

    def test_how_much_anonymous_data(self) -> None:
        for given, level in (("", "full"), ("yes", "full"), ("No", "off"), ("errori", "errors"), ("nope", "off")):
            with self.subTest(given):
                self.assertEqual(stats.level(self.run_of(ANON_STATS=given).settings), level)
        self.assertEqual(stats.level(self.run_of(ANON_STATS="off", SIGNIN="pin").settings), "full")
        self.assertEqual(stats.level(self.run_of(ANON_STATS="off", RDP_REMOTE_GUARD="on").settings), "full")
        self.assertEqual(stats.level(self.run_of().settings, "off"), "off")

    def test_a_failed_step_stops_no_other(self) -> None:
        def broken(_run: apply.Run) -> None:
            raise OSError("disk full")

        done: list[str] = []
        with (
            mock.patch.object(apply, "STEPS", (broken, lambda _run: done.append("network"))),
            mock.patch.object(apply.device, "APPLY_LOCK", self.dir / "lock"),
            mock.patch.object(apply.device, "APPLYING", self.dir / "applying"),
            mock.patch.object(apply.pin, "migrate"),
        ):
            self.assertEqual(apply.main(["boot"]), 0)
        self.assertEqual((done, self.said), (["network"], ["apply: broken failed: disk full"]))


# another program takes the lock of a file it can read, says "held" and keeps it
HOLD = (
    "import fcntl,sys; f=open(sys.argv[1]); fcntl.flock(f, int(sys.argv[2]))\n"
    "print('held', flush=True); sys.stdin.read()"
)


class Locks(unittest.TestCase):
    """What the kiosk account can do to the locks of root."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name)
        self.dir.chmod(0o755)

    def kiosk(self, path: Path, kind: int = fcntl.LOCK_EX) -> subprocess.Popen[str]:
        account = pwd.getpwnam("kiosk")
        child = subprocess.Popen(
            [sys.executable, "-c", HOLD, str(path), str(kind)],
            user=account.pw_uid,
            group=account.pw_gid,
            extra_groups=[],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self.addCleanup(child.communicate)
        return child

    def test_the_kiosk_cannot_open_a_lock_of_root_even_one_made_open_before(self) -> None:
        lock = self.dir / "settings.lock"
        lock.touch()
        lock.chmod(0o644)
        first = self.kiosk(lock, fcntl.LOCK_SH)
        self.assertEqual(first.stdout.readline(), "held\n")  # open to all, it answers
        first.communicate()  # and lets go
        with files.locked(lock, 0) as mine:
            self.assertTrue(mine)
        self.assertEqual(self.kiosk(lock).stdout.readline(), "")

    def test_apply_is_seen_to_work_and_nobody_holds_it_up(self) -> None:
        seen: list[bool] = []
        with (
            mock.patch.object(apply, "STEPS", (lambda _run: seen.append(files.held(apply.device.APPLYING)),)),
            mock.patch.object(apply.device, "APPLYING", self.dir / "applying"),
            mock.patch.object(apply.device, "APPLY_LOCK", self.dir / "apply.lock"),
            mock.patch.object(apply.pin, "migrate"),
            mock.patch.object(apply, "LOCK_WAIT", 0),
        ):
            self.assertEqual(apply.main(["boot"]), 0)
            self.assertEqual(self.kiosk(self.dir / "applying", fcntl.LOCK_SH).stdout.readline(), "held\n")
            self.assertEqual(apply.main(["boot"]), 0)
        self.assertEqual(len(seen), 2)
        self.assertTrue(seen[0])

    def test_an_event_is_written_whoever_holds_the_log(self) -> None:
        log = self.dir / "events.log"
        log.touch()
        with mock.patch.object(paths, "EVENTS", log), mock.patch.object(events, "LOCK_WAIT", 0):
            with log.open("rb") as holder:
                fcntl.flock(holder, fcntl.LOCK_SH)
                writer = threading.Thread(target=events.event, args=("still said",), daemon=True)
                writer.start()
                writer.join(3)
                self.assertFalse(writer.is_alive())
            events.shorten()
        self.assertIn("still said", log.read_text())


if __name__ == "__main__":
    unittest.main()
