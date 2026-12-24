"""The anonymous data: when it is sent again, and what the records of the device say."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from otr import conf, paths, stats, stats_data, stats_log


class Sending(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.disk, self.memory = Path(folder.name) / "disk", Path(folder.name) / "memory"
        self.disk.mkdir()
        for target, name, value in (
            (paths, "STATE", self.disk),
            (paths, "EVENTS", self.disk / "events"),
            (stats_data.Stamps, "memory", self.memory),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_errors_not_sent_go_at_the_next_report_also_from_a_full_disk(self) -> None:
        paths.EVENTS.write_text("")
        os.utime(paths.EVENTS, (1, 1))
        for full in (False, True):
            with self.subTest(full=full):
                posted: list[object] = []
                write = stats_data.Stamps._write

                def refused(path: Path, now: int, text: str | None, full: bool = full) -> None:
                    if full and path.parent == self.disk:
                        raise OSError(28, "No space left on device")
                    write(path, now, text)

                with (
                    mock.patch.object(stats_data.Stamps, "_write", staticmethod(refused)),
                    mock.patch.object(stats_data.Data, "week_due", return_value=False),
                    mock.patch.object(stats_data.Data, "everything", return_value=[("otr_errors", "e_x", 1)]),
                    mock.patch.object(stats, "post", lambda items: bool(posted.append(items))),
                ):
                    for _ in range(2):  # two reports, one after the other
                        stats.send(stats_data.Data(printing=False), "errors")
                self.assertEqual(len(posted), 2)

    def test_switched_off_the_id_goes(self) -> None:
        (self.disk / "anon-id").write_text("x")
        self.memory.mkdir()
        (self.memory / "anon-id").write_text("x")
        with mock.patch.object(stats, "level", return_value="off"), mock.patch.object(conf, "Layers"):
            stats.main([])
        self.assertEqual([*self.disk.glob("anon*"), *self.memory.glob("anon*")], [])


class Records(unittest.TestCase):
    def test_a_line_by_the_first_rule_that_knows_it(self) -> None:
        for line, kind in (
            ("attempt 2 for anna on b failed after 3s (code 131, vm): x", "connect-failed 131"),
            ("watchdog: FreeRDP received nothing over UDP: x", "udp-stalled"),
            ("watchdog: FreeRDP hangs", "session-frozen"),
            ("session of anna opened (broker b)", ""),
        ):
            with self.subTest(line):
                self.assertEqual(stats_log.first_of(stats_log.PROBLEMS, line), kind)

    def test_the_hardware_test(self) -> None:
        report = (
            "- `FAIL` **Wi-Fi Adapter**: x\n- `WARN` **Sound**: none\n- `WARN` **Disk**: old\n"
            "- `WARN` **Missing firmware**: failed to load a/b.bin (-2); x\n"
        )
        self.assertEqual(
            stats_log.hardware_test_problems(report),
            ["hardware-test-fail wi-fi-adapter", "hardware-test-warn sound", "missing-firmware a_b.bin"],
        )

    def test_the_starts_that_ended_without_a_shutdown(self) -> None:
        said = {"-2": "1000.5 pc kernel: x\n", "-1": "1001.5 pc systemd-journald: Journal stopped\n"}

        def journal(_program: str, *arguments: str) -> str:
            if "--list-boots" in arguments:
                return "".join(("[", ",".join(f'{{"index": {i}, "last_entry": 1000000000}}' for i in (-2, -1, 0)), "]"))
            return said[arguments[1]]

        with mock.patch.object(stats_log.shell, "output", journal):
            self.assertEqual((stats_log.unclean_stops(900), stats_log.unclean_stops(2000)), (1, 0))


if __name__ == "__main__":
    unittest.main()
