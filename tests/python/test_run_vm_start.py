"""A virtual machine the broker starts at the sign-in: waited for from the first attempt, no failed attempt."""

import re
import unittest

from fakes import ANSWERED, CONNECTING, DESKTOP, Person, ended, event
from otr import events, stats_log
from otr.session.run import Result
from run_room import SessionRoom

# what FreeRDP ends with when the time to become active runs out, broker answered or not
TIMEOUT = ended(131, "ERRCONNECT_ACTIVATION_TIMEOUT")
BOOTING = event("status", code=0x503)  # the broker says it starts the virtual machine
STARTING = CONNECTING + ANSWERED + BOOTING + TIMEOUT
WAITING = "desktop of frank: the virtual machine is starting, waiting (up to 5 min)"


class VmStart(SessionRoom):
    def test_the_vm_is_waited_for_from_the_first_attempt(self) -> None:
        for refused in (1, 2, 3):
            with self.subTest(refused=refused):
                self.forget()
                self.turns(*[STARTING] * refused, DESKTOP + ended(12))
                self.assertEqual(self.sign_in(), Result.OVER)
                self.assertEqual(self.runs(), refused + 1)
                self.assertNotIn("attempt ", self.events())
                self.assertEqual(self.events().count(WAITING), 1)
                self.assertNotIn("not ready", self.events())
                self.assertEqual(self.waited_screens(), refused)

    def forget(self) -> None:
        for name in ("runs", "events", *(f"turn.{n}" for n in range(1, 6))):
            (self.folder / name).unlink(missing_ok=True)

    def waited_screens(self) -> int:
        return [heading for heading, _ in self.person.screens].count("P_VMWAIT_T")

    def test_the_whole_wait_is_said_when_the_desktop_opens(self) -> None:
        self.turns(STARTING, STARTING, DESKTOP + ended(12))
        self.sign_in()
        found = re.findall(r"desktop of frank: virtual machine ready after ([0-9]+) s of waiting", self.events())
        self.assertEqual(len(found), 1)
        self.assertGreaterEqual(int(found[0]), 25)  # 5 s, an attempt, 20 s

    def test_the_screens_say_the_wait_not_attempts(self) -> None:
        self.turns(STARTING, STARTING, DESKTOP + ended(12))
        self.sign_in()
        connecting = [screen.said[0] for heading, screen in self.person.screens if heading == "P_TITLE"]
        self.assertEqual(
            [line.split("\n")[0] for line in connecting], ["P_CONNECTING  (P_ATTEMPT 1)", "P_VMWAIT_T", "P_VMWAIT_T"]
        )

    def test_nothing_is_counted_as_an_error(self) -> None:
        self.turns(STARTING, STARTING, STARTING, DESKTOP + ended(12))
        self.sign_in()
        lines = events.read()
        self.assertEqual([kind for line in lines if (kind := stats_log.first_of(stats_log.PROBLEMS, line))], [])
        first = stats_log.first_desktop(lines)
        assert first
        self.assertEqual(first[0], 0)

    def test_the_button_ends_the_wait_after_one_attempt(self) -> None:
        self.turns(STARTING)
        self.assertEqual(self.sign_in(Person(cancel_on="P_VMWAIT_T")), Result.SIGN_IN)
        self.assertEqual(self.runs(), 1)
        self.said(WAITING, "waiting for the desktop of frank after 0 min cancelled by the user")
        self.assertNotIn("attempt ", self.events())

    def times_shown(self, heading: str) -> list[int]:
        """The seconds the screens of HEADING showed as time waited."""
        said = "\n".join(line for name, screen in self.person.screens if name == heading for line in screen.said)
        return [int(m) * 60 + int(s) for m, s in re.findall(r"P_VMWAIT (\d+):(\d\d)$", said, re.MULTILINE)]

    def test_the_wait_is_counted_on_the_screen_in_seconds_up_to_five_minutes(self) -> None:
        self.turns(STARTING)
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        times = self.times_shown("P_VMWAIT_T")
        self.assertLessEqual(times[0], 2)  # (the first words of the screen have 0:00, then every second)
        self.assertGreater(len(set(times)), 100)  # second by second, not minute by minute
        self.assertEqual(times, sorted(times))
        self.assertTrue(270 <= times[-1] <= 330, times[-1])  # given up at the first look past five minutes

    def test_the_time_goes_on_the_screen_of_the_attempts_too(self) -> None:
        self.turns(STARTING, STARTING, DESKTOP + ended(12))
        self.sign_in()
        connecting = [screen.said[0] for heading, screen in self.person.screens if heading == "P_TITLE"]
        self.assertNotIn("P_VMWAIT ", connecting[0])  # no wait yet
        self.assertRegex(connecting[1], r"\nP_VMWAIT 0:\d\d$")

    def test_a_vm_that_never_comes_is_one_failure_after_five_minutes(self) -> None:
        self.turns(STARTING)
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.said("desktop of frank still not ready after 5 min: giving up", "attempts: vm")
        self.assertNotIn("virtual machine ready", self.events())
        counted = [kind for line in events.read() if (kind := stats_log.first_of(stats_log.PROBLEMS, line))]
        self.assertEqual(counted, [])  # counted by the event of the access, not a second time
        found = [(a["outcome"], a["reason"]) for a in stats_log.accesses(0, True)]
        self.assertEqual(found, [("gave-up", "ACTIVATION_TIMEOUT")])

    def test_every_other_failure_is_still_a_failed_attempt(self) -> None:
        for name, settings, turn in (
            ("a broker that hangs before it answers", {}, CONNECTING + TIMEOUT),
            ("another error", {}, CONNECTING + ANSWERED + ended(131, "ERRCONNECT_CONNECT_TRANSPORT_FAILED")),
            ("one PC, no broker", {"SETUP": "workgroup"}, STARTING),
        ):
            with self.subTest(name):
                self.forget()
                self.settings(BROKER="broker.example.test", RDP_AUTH="ntlm", **{"DOMAIN": "example.test", **settings})
                self.turns(turn, DESKTOP + ended(12))
                self.assertEqual(self.sign_in(), Result.OVER)
                self.said("attempt 1 for frank on broker.example.test failed after ")
                self.assertNotIn("is starting", self.events())
                self.assertEqual(self.waited_screens(), 0)


if __name__ == "__main__":
    unittest.main()
