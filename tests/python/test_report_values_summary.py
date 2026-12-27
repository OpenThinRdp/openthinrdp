"""The status of the device, value by value: what the manager reads."""

import os
import unittest
from collections.abc import Callable
from typing import Any, cast
from unittest import mock

from otr.report import probe, session, status, summary
from otr.report.share import Share
from otr.report.status import Facts
from recorder import noted, settings
from report_values_room import Room

NO_FACTS = cast(Facts, None)  # the rows under test do not look at what is known of the device
NO_SHARE = cast(Share, None)  # nothing of the folder is used before the answer


class Values(Room):
    def test_the_lines_of_the_values_read_from_the_system(self) -> None:
        said = {"uptime": "up 2 days\n", "systemd-analyze": "Startup = 9.5s\nmore = 1s\n", "timedatectl": "yes\n"}
        self.patch((status.shell, "output", lambda *a, **_: said[a[0]]))
        of = dict(status.VALUES)
        self.assertEqual(
            (of["UPTIME"](NO_FACTS), of["BOOT_TIME"](NO_FACTS), of["TIME_SYNC"](NO_FACTS)), ("2 days", "9.5s", "yes")
        )
        facts = mock.Mock(unattended=("checked", "updated"))
        self.assertEqual((of["LAST_UPDATE_CHECK"](facts), of["LAST_UPDATE"](facts)), ("checked", "updated"))
        source = self.room / "branding/source"
        self.patch((status.paths, "STATE", self.room))
        self.assertEqual(status.branding(NO_FACTS), "logo=image splash=image")
        source.parent.mkdir()
        source.write_text("logo=common\nsplash=device\n")
        self.assertEqual(status.branding(NO_FACTS), "logo=common splash=device")

    def test_a_value_that_cannot_be_read_never_stops_the_report(self) -> None:
        def broken(error: Exception) -> Any:
            def read(_facts: object) -> str:
                raise error

            return read

        kinds = (OSError("o"), ValueError("v"), KeyError("k"), IndexError("i"))
        values = [(type(e).__name__, broken(e)) for e in kinds]
        values += [("NONE", lambda _: None), ("A", lambda _: "1")]
        self.patch((status, "VALUES", values), (status.paths, "STATE", self.room), (status.events, "once", mock.Mock()))
        facts = mock.Mock()
        facts.settings.keys = []
        lines = list(status.values(facts))
        self.assertEqual(lines, ["OSError=", "ValueError=", "KeyError=", "IndexError=", "A=1"])

    def test_session_line_and_the_name_of_the_server(self) -> None:
        self.patch((session.shell, "output", lambda *a, **_: "192.0.2.1 server\n"))
        facts = mock.Mock(in_session=True)
        facts.kiosk.return_value = "192.0.2.1:3389"
        self.assertEqual(session.session_server(facts), "server")
        facts.kiosk.return_value = "1 100 0 0 0 0"
        self.assertEqual(session.quality(facts), "10.0 ms 0 kbit/s")
        facts.kiosk.return_value = "0 100 0 0 0 0"
        self.assertIsNone(session.quality(facts))

    def test_the_test_of_the_folder_asks_the_pin(self) -> None:
        check = mock.Mock()
        check.return_value.value = "PIN_WRONG"
        self.patch((probe, "started_by_kiosk", lambda: True), (probe.pin, "check", check))
        self.assertEqual(probe.test({}, mock.Mock()), ("PIN_WRONG", ""))


class Summary(Room):
    def test_the_columns(self) -> None:
        names = "STATE HOSTNAME IP MAC NETWORK DEFAULT_USER SESSION UPDATED TIME_SYNC MONITORS FAILED_UNITS "
        self.assertEqual(" ".join(summary.COLUMNS), names + "SOFTWARE FREERDP CENTRAL_CONFIG")
        self.assertEqual((summary.MOST_STATUS, summary.MOST_SUMMARY), (65536, 16 * 1048576))

    def test_no_formula_in_a_cell(self) -> None:
        for value in ("=1", "+1", "@a", "-1"):
            self.assertEqual(summary.cell(value), f'"\'{value}"')
        self.assertEqual(summary.cell('a"'), '"a"""')

    def state(self, minutes: int, failed: str = "none") -> str:
        now = 1_800_000_000
        report = {"UPDATED_UTC": summary.time.strftime(summary.events.UTC, summary.time.gmtime(now - minutes * 60))}
        report["FAILED_UNITS"] = failed
        return summary.row(report, now).split(";")[0].strip('"')

    def test_the_state_of_a_device(self) -> None:
        self.assertEqual(self.state(15), "ok")
        self.assertEqual(self.state(16), "NOT UPDATED for 16 min (off or offline)")
        self.assertEqual(self.state(-15), "ok")
        self.assertEqual(self.state(-16), "CLOCK WRONG, 16 min ahead")
        self.assertEqual(self.state(0, "x"), "FAILED units")
        self.assertEqual(self.state(0, ""), "ok")

    def test_due(self) -> None:
        share = mock.Mock(root=self.room)
        (self.room / "status").mkdir()
        now = 1_800_000_000.0
        own = {"HOSTNAME": "pc", "IP": "1"}
        self.assertTrue(summary.due(share, own, now))
        mine, table = self.room / "status/pc.txt", self.room / "status/SUMMARY.csv"
        mine.write_text("")
        table.write_text(f"head\n{summary.row(own, now)}\n")
        self.patch((summary.conf, "Layers", lambda: mock.Mock(report_minutes=lambda: 2)))
        for age, due in ((59, False), (60, True)):
            os.utime(table, (now, now))
            os.utime(mine, (now + age, now + age))
            self.assertEqual(summary.due(share, own, now), due, age)
        os.utime(mine, (now, now))
        self.assertTrue(summary.due(share, {**own, "IP": "2"}, now))
        self.assertTrue(summary.due(share, {**own, "HOSTNAME": "pc", "MAC": "m"}, now))

    def test_the_sessions_elsewhere(self) -> None:
        kept: list[list[dict[str, str]]] = []
        now = 1_800_000_000.0
        stamp: Callable[[int], str] = lambda ago: summary.time.strftime(
            summary.events.UTC, summary.time.gmtime(now - ago * 60)
        )
        reports = [{"HOSTNAME": str(m), "UPDATED_UTC": stamp(m)} for m in (10, -10, 11, 0)]
        self.patch(
            (summary, "_reports", lambda _: reports),
            (summary, "due", lambda *_: False),
            (summary.elsewhere, "keep", kept.append),
            (summary.time, "time", lambda: now),
        )
        summary.write(NO_SHARE, "HOSTNAME=0\n")
        self.assertEqual([r["HOSTNAME"] for r in kept[0]], ["10", "-10"])


class Probe(Room):
    def test_what_mount_said(self) -> None:
        said: list[str] = []
        self.patch((probe.events, "event", said.append))
        folder = self.room / "m"
        folder.mkdir()
        judge: Callable[..., object] = lambda code, error="": probe.judge("//s/f", folder, code, error)
        self.assertEqual(judge(0), ("SHARE_TEST_NOCONFIG", ""))
        (folder / "config").mkdir()
        self.assertEqual(judge(0), ("SHARE_TEST_OK", ""))
        self.assertEqual(judge(1), ("SHARE_TEST_HOST", ""))
        self.assertIn("(no answer in 20 s)", said[-1])
        self.assertEqual(judge(1, "x\n" + "y" * 200), ("SHARE_TEST_OTHER", "y" * 160))
        self.assertIn("(x\n", said[-1])
        self.assertEqual(probe.judge("//s/f", folder / "none", 0, ""), ("SHARE_TEST_AUTH", ""))

    def test_read_and_unmounted_at_once(self) -> None:
        done: list[str] = []
        self.patch(
            (probe.paths, "RUN", self.room),
            (probe.share, "mount", lambda *a: noted(done, a[3], mock.Mock(returncode=1, stdout="boom\n"))),
            (probe.shell, "succeeds", lambda *c: noted(done, c[0], True)),
            (probe.events, "event", lambda _: None),
        )
        who = probe.Account("u", "p", "d")
        with self.assertRaises(AttributeError):
            who.user = "x"  # type: ignore[misc]  # frozen: that it refuses is the test
        self.assertEqual(probe.read("//s/f", who), ("SHARE_TEST_OTHER", "boom"))
        self.assertEqual(done, ["ro", "mountpoint", "umount"])
        self.patch((probe.shell, "succeeds", lambda *c: noted(done, c[0], False)))
        done.clear()
        probe.read("//s/f", who)
        self.assertEqual(done, ["ro", "mountpoint"])

    def test_the_form(self) -> None:
        self.patch((probe, "started_by_kiosk", lambda: False), (probe, "Device", lambda: mock.Mock(folder_login="")))
        self.assertEqual(probe.test({"MGMT_SHARE": "x"}, settings({})), ("SHARE_TEST_NONE", ""))
        self.assertEqual(probe.test({"MGMT_SHARE": "\\\\s\\f"}, settings({})), ("SHARE_TEST_NOACCOUNT", ""))
        typed = "MGMT_SHARE=//s/f\nLANGUAGE=it\n"
        for key, code in (("SHARE_TEST_OK", 0), ("SHARE_TEST_NOCONFIG", 0), ("SHARE_TEST_AUTH", 1)):
            with (
                mock.patch.object(probe.sent, "typed", return_value=typed),
                mock.patch.object(probe.conf, "Layers", lambda: settings({})),
                mock.patch.object(probe, "test", lambda *_, key=key: (key, "d")),
                mock.patch.object(probe.texts, "Texts", lambda _: mock.Mock(say=lambda k, d: k)),
                mock.patch("builtins.print") as shown,
            ):
                self.assertEqual(probe.main(), code)
            shown.assert_called_once_with(key)


if __name__ == "__main__":
    unittest.main()
