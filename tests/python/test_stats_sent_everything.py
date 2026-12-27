"""The anonymous data, value by value, on a device of which everything is known: what goes, under which name, when."""

import contextlib
import json
import os
import unittest
from collections.abc import Iterator
from typing import Any
from unittest import mock

import fakes
from otr import stats, stats_data, stats_log
from recorder import noted
from stats_sent_room import NOW, WEEK, Machine


class Everything(Machine):
    def events_of(self, level: str, week: bool, since: int = NOW - 100) -> list[str]:
        items = self.data().everything(level, week, since)
        return list(dict.fromkeys(event for event, _, _ in items))

    def setUp(self) -> None:
        super().setUp()
        self.events((NOW - 3000, "watchdog: FreeRDP hangs"), (NOW - 50, "session of a opened (b)"))
        os.utime(self.put("log/selftest.md", "- `FAIL` **Sound**: x\n"), (NOW - 100, NOW - 100))

    def test_what_goes_at_each_level(self) -> None:
        for level, week, since, events in (
            ("full", True, NOW - 100, ["otr_first", "otr_hardware", "otr_week"]),
            ("full", False, NOW - 4000, ["otr_first", "otr_hardware", "otr_errors"]),
            ("errors", True, NOW - 4000, ["otr_first", "otr_hardware", "otr_errors"]),
            ("off", True, NOW - 4000, []),
        ):
            with self.subTest(level=level, week=week):
                self.assertEqual(self.events_of(level, week, since), events)

    def test_the_problems_of_the_week_are_of_the_whole_week(self) -> None:
        for since in (NOW - 100, NOW - WEEK):
            items = self.data().everything("full", True, since)
            found = self.found(items, "otr_week")
            self.assertEqual((found["problems"], found["sessions"], found["version"]), (1, 1, "0.5.0"), since)
        errors = self.data().everything("errors", False, NOW - 4000)
        found = self.found(errors, "otr_errors")
        self.assertEqual((found["version"], found["network"], found["e_session_frozen"]), ("0.5.0", "cable", 1))


class Records(Machine):
    def test_how_the_device_was_used(self) -> None:
        self.events(
            (NOW - 10, "session of a opened (b)"),
            (NOW - 9, "session quality of a: latency 4 ms, 10 kbit/s), 90 min, over UDP"),
            (NOW - 8, "session quality of a: latency 8 ms, 10 kbit/s), 18000 s, over TCP"),
            (NOW - 7, "sign-in of a: 10 s (broker 1 s, VM 2 s, Windows 3 s)"),
            (NOW - 6, "sign-in screen ready 31 s after power on"),
        )
        found = [(key, value) for _, key, value in stats_log.usage(NOW - 10 - 1)]
        self.assertEqual(
            found,
            [
                ("sessions", 1),
                ("days_used", 1),
                ("session_hours", "6.5"),
                ("sessions_udp", 1),
                ("sessions_tcp", 1),
                ("latency_ms", "6.0"),
                ("signin_s", "10.0"),
                ("signin_broker_s", "1.0"),
                ("signin_vm_s", "2.0"),
                ("signin_windows_s", "3.0"),
                ("start_to_signin_s", 31),
            ],
        )
        self.assertEqual(stats_log.usage(NOW - 6)[0], ("otr_week", "sessions", 0))
        self.assertEqual(len(stats_log.since_lines(NOW - 10)), 4)  # strictly after

    def test_every_kind_of_problem(self) -> None:
        for line, kind in (
            ("watchdog: FreeRDP received nothing over UDP", "udp-stalled"),
            ("power off with a session still open", "switched-off-in-session"),
            ("watchdog: FreeRDP x", "session-frozen"),
            ("no desktop after 90 s, stopped", "connect-timeout"),
            ("session of a DROPPED after 1s (VM restarting, code 5): x", "session-dropped vm-restart"),
            ("session of a DROPPED after 1s, code 9): x", "session-dropped 9"),
            ("session of a dropped after 1s before the desktop was ready (code 3)", "dropped-before-desktop 3"),
            ("connection check of b: rdp-answers", "cannot-connect rdp-answers"),
            ("connection check after saving: far", "setup-check far"),
            ("connected after the connection help (name)", "connected-after-help name"),
            ("software update 0.5 FAILED", "update-failed"),
            ("the settings screen failed", "screen-failed"),
            ("hardware test: done, 2 problems", "hardware-test-problems"),
            ("hardware test: done, 0 problems", ""),
        ):
            with self.subTest(line):
                self.assertEqual(stats_log.first_of(stats_log.PROBLEMS, line), kind)

    def test_the_kernel_and_the_hardware_test(self) -> None:
        self.said["journalctl"] = "x[1]: segfault at 0\ni915: GPU HANG\nBUG: oh\nfine\n"
        self.events((NOW - 5, "hardware test: done"))
        self.put("log/selftest.md", "- `WARN` **Graphics driver**: none\n- `WARN` **Missing firmware**: load for f/w\n")
        with mock.patch.object(stats_log, "unclean_stops", return_value=2):
            found = stats_log.problems(NOW - 10)
        self.assertEqual(
            found,
            [
                "hardware-test-warn graphics-driver",
                "missing-firmware f_w",
                "crash x",
                "graphics-hang",
                "kernel-error",
                *["stopped-without-shutdown"] * 2,
            ],
        )

    def test_the_starts_cut_off(self) -> None:
        boots = [{"index": i, "last_entry": 1000 * 1_000_000} for i in range(-40, 1)]
        asked: list[str] = []

        def journal(_program: str, *arguments: str) -> str:
            if "--list-boots" in arguments:
                return json.dumps(boots)
            asked.append(arguments[1])
            return "1000.000001 pc kernel: cut\n"

        with mock.patch.object(stats_log.shell, "output", journal):
            self.assertEqual(stats_log.unclean_stops(1000), 30)
            self.assertEqual(asked[0], "-30")
        for said in ("", "[{}]", "1"):
            with mock.patch.object(stats_log.shell, "output", lambda *_, said=said: said):
                self.assertEqual(stats_log.unclean_stops(0), 0, said)


class Sent(Machine):
    def setUp(self) -> None:
        super().setUp()
        self.posted: list[tuple[dict[str, Any], dict[str, Any], float]] = []
        self.status = 200
        fakes.patch_all(self, [(stats.urllib.request, "urlopen", self.answer)])

    @contextlib.contextmanager
    def answer(self, message: Any, timeout: float) -> Iterator[mock.Mock]:
        self.posted.append((json.loads(message.data), dict(message.header_items()), timeout))
        yield mock.Mock(status=self.status)

    def test_one_request_with_every_event(self) -> None:
        items: list[tuple[str, str, object]] = [
            ("a", "n", "7"),
            ("a", "f", "1.5"),
            ("a", "neg", "-3"),
            ("a", "w", "1.2.3"),
            ("a", "usb", "x"),
        ]
        items += [("a", "usb", "y"), ("b", "detail", "d"), ("b", "m", "-1.5")]
        self.assertTrue(stats.post(items, "me"))
        body, headers, timeout = self.posted[0]
        self.assertEqual(timeout, 15)
        self.assertEqual(headers, {"Content-type": "application/json", "User-agent": "OpenThinRDP"})
        self.assertEqual(body["api_key"], stats.KEY)
        stamp = body["batch"][0]["timestamp"]
        common = {"$process_person_profile": False, "$lib": "openthinrdp"}
        expected = [
            ("a", {**common, "n": 7, "f": 1.5, "neg": -3, "w": "1.2.3", "usb": ["x", "y"]}),
            ("b", {**common, "detail": ["d"], "m": -1.5}),
        ]
        batch = [{"event": e, "distinct_id": "me", "timestamp": stamp, "properties": p} for e, p in expected]
        self.assertEqual(body["batch"], batch)
        self.status = 204
        self.assertFalse(stats.post(items, "me"))

    def test_the_id_is_made_once_also_on_a_full_disk(self) -> None:
        first = stats.device_id()
        self.assertEqual(((self.room / "state/anon-id").read_text(), stats.device_id()), (f"{first}\n", first))
        (self.room / "state/anon-id").unlink()
        (self.room / "state").rmdir()
        second = stats.device_id()
        self.assertEqual(((self.room / "memory/anon-id").read_text(), stats.device_id()), (f"{second}\n", second))
        self.assertNotEqual(first, second)
        (self.room / "memory/anon-id").write_text("not an id")
        self.assertNotIn(stats.device_id(), (first, second, "not an id"))


class Sending(Machine):
    def setUp(self) -> None:
        super().setUp()
        self.items: list[tuple[str, str, object]] = [("otr_errors", "e_x", 1)]
        self.posted, self.answered, self.due = 0, True, False
        self.since: list[object] = []
        fakes.patch_all(
            self,
            (
                (stats, "post", self.post),
                (stats_data.Data, "week_due", lambda _: self.due),
                (stats_data.Data, "everything", lambda _, level, week, since: noted(self.since, since, self.items)),
            ),
        )
        os.utime(self.put("log/events.log"), (NOW - 100, NOW - 100))
        self.stamps = stats_data.Stamps()

    def post(self, _items: object) -> bool:
        self.posted += 1
        return self.answered

    def send(self, later: int = 0, level: str = "errors") -> int:
        before = self.posted
        with mock.patch("time.time", return_value=NOW + later):
            stats.send(stats_data.Data(False), level)
        return self.posted - before

    def stamp(self, name: str) -> int:
        with mock.patch("time.time", return_value=NOW + WEEK):
            return self.stamps.time(name)

    def test_errors_at_once_and_then_together(self) -> None:
        self.assertEqual(self.send(), 1)
        self.assertEqual(self.stamp("stats-errors-sent"), NOW)
        self.assertEqual(self.since, [NOW - WEEK])
        os.utime(self.room / "log/events.log", (NOW + 10_000, NOW + 10_000))
        self.assertEqual([self.send(599), self.send(600)], [0, 1])
        self.assertEqual(self.since[-1], NOW)  # since the errors sent last

    def test_nothing_new_is_looked_at_again_after_an_hour(self) -> None:
        self.stamps.set("stats-errors-checked", NOW - 100)  # the second of the last line
        self.assertEqual([self.send(3499), self.send(3500)], [0, 1])
        self.stamps.set("stats-errors-checked", NOW - 101)
        self.assertEqual(self.send(3600 * 2), 1)
        (self.room / "log/events.log").unlink()
        self.stamps.set("stats-errors-checked", NOW + 3600 * 4)
        self.assertEqual(self.send(3600 * 4 + 5), 0)

    def test_the_week_and_what_is_marked(self) -> None:
        self.due = True
        self.items = [("otr_first", "a", 1), ("otr_hardware", "b", 1), ("otr_errors", "c", 1)]
        self.assertEqual(self.send(level="full"), 1)
        for name in ("stats-sent", "stats-errors-sent", "stats-first-connection", "stats-hardware-sent"):
            self.assertEqual(self.stamp(name), NOW, name)
        self.assertEqual(self.stamps.text("stats-version"), "0.5.0")

    def test_only_what_went_is_marked(self) -> None:
        self.items = []
        self.assertEqual(self.send(), 0)
        self.assertEqual([self.stamps.has(n) for n in ("stats-sent", "stats-errors-sent")], [False, False])

    def test_the_time_of_the_look_at_the_records_is_kept(self) -> None:
        self.items = []
        self.send()
        self.assertEqual(self.stamp("stats-errors-checked"), NOW)
        self.stamps.set("stats-errors-sent", NOW - 100)
        self.stamps.forget("stats-errors-checked")
        self.send()
        self.assertEqual(self.stamp("stats-errors-checked"), NOW - 100)  # too soon: from the errors sent last

    def test_without_internet_again_after_an_hour(self) -> None:
        self.answered = False
        self.assertEqual(self.send(), 1)
        self.assertFalse(self.stamps.has("stats-errors-checked"))
        self.assertFalse(self.stamps.has("stats-errors-sent"))
        self.answered = True
        self.assertEqual([self.send(3599), self.send(3600)], [0, 1])


class Report(Machine):
    def test_what_became_of_it_is_said(self) -> None:
        self.put("log/selftest.md", "report")
        for answered, said in ((True, "hardware report sent"), (False, "hardware report not sent")):
            self.put("log/events.log")
            with mock.patch.object(stats, "post", return_value=answered), mock.patch("time.time", return_value=NOW):
                self.assertEqual(stats.send_report(stats_data.Data(False), "full"), answered)
            self.assertIn(said, (self.room / "log/events.log").read_text())


if __name__ == "__main__":
    unittest.main()
