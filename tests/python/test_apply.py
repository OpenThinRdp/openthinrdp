"""The settings put on the system: each step writes what changed and nothing else; the commands stood in for."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from otr import apply, conf, paths, stats
from otr.kiosk import keyboard


class Steps(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.ran: list[str] = []
        self.said: list[str] = []
        self.enabled: set[str] = set()
        for target, name, value in (
            (apply, "ETC", self.dir),
            (apply, "ZONES", self.dir / "zones"),
            (apply.shell, "succeeds", self.succeeds),
            (apply.shell, "output", self.output),
            (apply.events, "event", self.said.append),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def succeeds(self, *command: object) -> bool:
        line = " ".join(str(word) for word in command)
        self.ran.append(line)
        return "is-active" not in line or command[-1] in self.enabled

    def output(self, *command: str) -> str:
        return "enabled\n" if command[-1] in self.enabled else "disabled\n"

    def run_of(self, now: bool = False, **given: str) -> apply.Run:
        settings = conf.Layers(())
        settings.layers = [given]
        self.ran.clear()
        return apply.Run(settings, now)

    def test_units_are_touched_only_when_not_so_yet(self) -> None:
        self.enabled = {"on"}
        apply.want(True, "on")
        apply.want(False, "off")
        self.assertEqual([line for line in self.ran if " is-" not in line], [])
        apply.want(True, "off")
        self.assertEqual(self.ran[-3::2], ["systemctl enable off", "systemctl start --no-block off"])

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

    def test_only_storage_of_usb_disks_in_media_is_unmounted(self) -> None:
        (self.dir / "mounts").write_text(
            "/dev/sda1 /boot/efi vfat rw 0 0\n/dev/sda2 /media/internal ext4 rw 0 0\n"
            "/dev/sdb1 /media/passed ext4 rw 0 0\n"
            "/dev/mmcblk0p1 /media/card vfat rw 0 0\n/dev/sde1 /mnt/other ext4 rw 0 0\n"
        )

        def stays(_libraries: str, _code: str, name: str) -> subprocess.CompletedProcess[bytes]:
            return subprocess.CompletedProcess([], int(name == "sdb1"))

        with mock.patch.object(apply.hardware, "PROC", self.dir), mock.patch.object(apply.shell, "call", stays):
            apply.unmount_passed()
        self.assertEqual(self.ran, ["systemd-mount --umount /media/passed"])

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

    def test_how_much_anonymous_data(self) -> None:
        for given, level in (("", "full"), ("yes", "full"), ("No", "off"), ("errori", "errors"), ("nope", "off")):
            with self.subTest(given):
                self.assertEqual(stats.level(self.run_of(ANON_STATS=given).settings), level)
        self.assertEqual(stats.level(self.run_of(ANON_STATS="off", SIGNIN="pin").settings), "full")
        self.assertEqual(stats.level(self.run_of().settings, "off"), "off")

    def test_a_failed_step_stops_no_other(self) -> None:
        def broken(_run: apply.Run) -> None:
            raise OSError("disk full")

        done: list[str] = []
        with (
            mock.patch.object(apply, "STEPS", (broken, lambda _run: done.append("network"))),
            mock.patch.object(apply.device, "APPLYING", self.dir / "lock"),
            mock.patch.object(apply.pin, "migrate"),
        ):
            self.assertEqual(apply.main(["boot"]), 0)
        self.assertEqual((done, self.said), (["network"], ["apply: broken failed: disk full"]))


if __name__ == "__main__":
    unittest.main()
