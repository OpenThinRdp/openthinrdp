"""The anonymous data: when it is sent again, and what the records of the device say."""

import contextlib
import http.client
import json
import os
import tempfile
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

import fakes
from otr import conf, events, paths, stats, stats_data, stats_log
from recorder import noted


class Sending(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.disk, self.memory = Path(folder.name) / "disk", Path(folder.name) / "memory"
        self.disk.mkdir()
        fakes.patch_all(
            self,
            (
                (paths, "STATE", self.disk),
                (paths, "EVENTS", self.disk / "events"),
                (stats_data.Stamps, "memory", self.memory),
            ),
        )

    def _two_reports(self, full: bool) -> None:
        posted: list[object] = []
        write = stats_data.Stamps._write

        def refused(
            path: Path, now: int, text: str | None, full: bool = full, write: Callable[..., None] = write
        ) -> None:
            if full and path.parent == self.disk:
                raise OSError(28, "No space left on device")
            write(path, now, text)

        with (
            mock.patch.object(stats_data.Stamps, "_write", staticmethod(refused)),
            mock.patch.object(stats_data.Data, "week_due", return_value=False),
            mock.patch.object(stats_data.Data, "everything", return_value=[("otr_errors", "e_x", 1)]),
            mock.patch.object(stats, "post", lambda items, posted=posted: bool(posted.append(items))),
        ):
            for later in (0, 3700):  # two reports, more than an hour apart
                with mock.patch("time.time", return_value=1_800_000_000 + later + 10_000 * full):
                    stats.send(stats_data.Data(printing=False), "errors")
        self.assertEqual(len(posted), 2)

    def test_errors_not_sent_go_an_hour_later_also_from_a_full_disk(self) -> None:
        paths.EVENTS.write_text("")
        os.utime(paths.EVENTS, (1, 1))
        for full in (False, True):
            with self.subTest(full=full):
                self._two_reports(full)

    def test_an_answer_cut_short_is_not_a_send(self) -> None:
        for error in (http.client.IncompleteRead(b""), http.client.BadStatusLine("x")):
            with self.subTest(error=error), mock.patch("urllib.request.urlopen", side_effect=error) as asked:
                self.assertFalse(stats.post([("e", "k", "v")]))
                self.assertEqual(asked.call_count, 1)

    def test_the_report_of_the_hardware_goes_when_asked_also_with_the_data_off(self) -> None:
        text = "## OpenThinRDP hardware report\n- `OK  ` **Memory**: 4 GB\n"
        (self.disk / paths.SELFTEST_LOG).write_text(text)
        site = "01234567-89ab-cdef-0123-456789abcdef"
        base = [("otr_hardware_report", "version", "0.5.0"), ("otr_hardware_report", "site", site)]
        posted: list[dict[str, Any]] = []

        def answer(message: Any, timeout: int) -> Any:  # PostHog
            posted.append(json.loads(message.data)["batch"][0])
            return contextlib.nullcontext(mock.Mock(status=200))

        self.enterContext(mock.patch.object(paths, "LOG", self.disk))
        self.enterContext(mock.patch.object(stats_data.Data, "base", lambda *_: base))
        with mock.patch("urllib.request.urlopen", answer):
            for level in ("full", "errors", "off", "off"):
                with mock.patch.object(stats, "level", return_value=level):
                    self.assertEqual(stats.main(["--report"]), 0)
        self.assertEqual({(e["event"], e["properties"]["report"]) for e in posted}, {("otr_hardware_report", text)})
        kept = (self.disk / "anon-id").read_text().strip()
        self.assertEqual([e["distinct_id"] == kept for e in posted], [True, True, False, False])
        self.assertNotEqual(posted[2]["distinct_id"], posted[3]["distinct_id"])
        self.assertEqual(["site" in e["properties"] for e in posted], [True, True, False, False])

    def test_a_report_not_sent_is_said(self) -> None:
        self.enterContext(mock.patch.object(paths, "LOG", self.disk))
        self.enterContext(mock.patch.object(stats, "level", return_value="full"))
        self.enterContext(mock.patch.object(stats_data.Data, "base", lambda *_: []))
        with mock.patch("urllib.request.urlopen", side_effect=OSError):
            self.assertEqual(stats.main(["--report"]), 1)  # no test was made
            (self.disk / paths.SELFTEST_LOG).write_text("report")
            self.assertEqual(stats.main(["--report"]), 1)  # no Internet
        self.assertIn("hardware report not sent", paths.EVENTS.read_text())

    def test_switched_off_the_id_goes(self) -> None:
        (self.disk / "anon-id").write_text("x")
        self.memory.mkdir()
        (self.memory / "anon-id").write_text("x")
        with mock.patch.object(stats, "level", return_value="off"), mock.patch.object(conf, "Layers"):
            stats.main([])
        self.assertEqual([*self.disk.glob("anon*"), *self.memory.glob("anon*")], [])


class Records(unittest.TestCase):
    def test_a_line_without_end_written_by_the_kiosk_holds_up_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "events"
            log.write_text("2026-12-25 10:00:00" + " session of " * 40_000 + "\n2026-12-25 10:00:01 screen ready\n")
            with mock.patch.object(paths, "EVENTS", log):
                started = time.monotonic()
                self.assertIn(("otr_week", "sessions", 0), stats_log.usage(0))
                self.assertLess(time.monotonic() - started, 5)
                self.assertEqual(events.read()[1], "2026-12-25 10:00:01 screen ready")

    def test_a_line_by_the_first_rule_that_knows_it(self) -> None:
        for line, kind in (
            ("attempt 2 for anna on b failed after 3s (code 131, vm): x", ""),  # an access says it, in its own event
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


class Hostile(unittest.TestCase):
    def test_numbers_that_are_none_in_the_log_the_kiosk_writes(self) -> None:
        many = "9" * 1900
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "events"
            log.write_text(
                "".join(
                    f"2026-12-25 10:00:00 {line}\n"
                    for line in (
                        "session quality of x: latency 1.2.3 ms, 10 kbit/s), 5 min, over UDP",
                        "session quality of x: latency . ms, 10 kbit/s), 5 min, over UDP",
                        f"session quality of x: latency 3 ms, 10 kbit/s), {many} min, over UDP",
                        "sign-in of x: . s (broker 1 s, VM 1 s, Windows 1 s)",
                        "sign-in of x: 2.5 s (broker 1..1 s, VM 1 s, Windows 1 s)",
                        f"sign-in screen ready {many} s after power on",
                    )
                )
            )
            with mock.patch.object(paths, "EVENTS", log):
                found = {key: value for _, key, value in stats_log.usage(0)}
        self.assertEqual((found["latency_ms"], found["session_hours"]), ("3.0", "0.2"))


class Offline(unittest.TestCase):
    def test_without_internet_the_records_are_read_once_an_hour(self) -> None:
        folder = self.enterContext(tempfile.TemporaryDirectory())
        read: list[int] = []
        with (
            mock.patch.object(paths, "STATE", Path(folder)),
            mock.patch.object(paths, "EVENTS", Path(folder) / "events"),
            mock.patch.object(stats_data.Stamps, "memory", Path(folder) / "memory"),
            mock.patch.object(stats_data.Data, "week_due", return_value=True),
            mock.patch.object(stats_data.Data, "everything", lambda *_: noted(read, 1, [("e", "k", 1)])),
            mock.patch.object(stats, "post", lambda _: False),
        ):
            for later, times in ((0, 1), (300, 1), (3500, 1), (3700, 2)):
                now = 1_800_000_000 + later
                with mock.patch("time.time", return_value=now):
                    stats.send(stats_data.Data(printing=False), "full")
                self.assertEqual(len(read), times, later)


if __name__ == "__main__":
    unittest.main()
