"""The anonymous data, value by value, on a device of which everything is known: what goes, under which name, when."""

import contextlib
import io
import unittest
from unittest import mock

import fakes
from otr import conf, paths, stats, stats_data
from recorder import noted
from stats_sent_room import Machine


class Run(Machine):
    def test_how_much_is_sent(self) -> None:
        for values, given, said in (
            ({}, "", "full"),
            ({"ANON_STATS": "off"}, "", "off"),
            ({"ANON_STATS": "OFF"}, "errors", "errors"),
            ({"ANON_STATS": "of"}, "", "off"),
            ({"ANON_STATS": "off", "SIGNIN": "password"}, "", "off"),
            ({"ANON_STATS": "off", "SIGNIN": "pin"}, "", "full"),
        ):
            with self.subTest(values=values, given=given):
                self.assertEqual(stats.level(fakes.layers(**values), given), said)

    def run_stats(self, *arguments: str, level: str = "full") -> tuple[int, str, list[str]]:
        done: list[str] = []
        out = io.StringIO()
        fakes.patch_all(
            self,
            (
                (conf, "for_a_program", self.layers),
                (stats, "level", lambda *_: level),
                (stats, "send", lambda _data, given: done.append(f"send {given}")),
                (stats, "forget", lambda: done.append("forget")),
                (stats_data.Data, "everything", lambda _, *a: noted(done, f"all {a[0]} {a[1]}", [("e", "k", 3)])),
            ),
        )
        with contextlib.redirect_stdout(out):
            code = stats.main(list(arguments))
        return code, out.getvalue(), done

    def test_print_shows_and_sends_nothing(self) -> None:
        self.assertEqual(self.run_stats("--print"), (0, "e k=3\n", ["all full True"]))

    def test_off_forgets_and_on_sends_one_at_a_time(self) -> None:
        self.assertEqual(self.run_stats(level="off"), (0, "", ["forget"]))
        self.assertEqual(self.run_stats(), (0, "", ["send full"]))
        with stats.files.locked(paths.STATE / "stats.lock", 0):
            self.assertEqual(self.run_stats()[2], [])

    def test_settings_that_cannot_be_read_send_nothing(self) -> None:
        with mock.patch.object(conf, "for_a_program", return_value=None):
            self.assertEqual(stats.main([]), 1)


if __name__ == "__main__":
    unittest.main()
