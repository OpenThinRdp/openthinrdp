"""Windows shut down or restarted from inside the session, and the quality of a session in numbers that hold."""

import json
import re
import unittest
from unittest import mock

from fakes import ANSWERED, CONNECTING, DESKTOP, Person, alive, ended, event, wait
from otr import events, stats_log
from otr.session import run, tell
from otr.session.progress import Traffic
from otr.session.run import Result
from run_room import SessionRoom


def server_said(info: int, name: str) -> str:
    """As FreeRDP ends when the server says why: exit code 255, the reason as it came."""
    said = event("ended", code=255, error="ERRINFO_" + name, info=info, info_name="ERRINFO_" + name)
    return DESKTOP + wait(30) + said + "exit 255\n"


SHUT_DOWN = server_said(0x19, "SERVER_SHUTDOWN")
RESTART = server_said(0x1A, "SERVER_REBOOT")
STARTING = CONNECTING + ANSWERED + ended(131, "ERRCONNECT_ACTIVATION_TIMEOUT")
RESTARTS = "session of frank: Windows is restarting: connecting again when it is back"


class Windows(SessionRoom):
    def nothing_wrong(self) -> None:
        lines = events.read()
        self.assertEqual([kind for line in lines if (kind := stats_log.first_of(stats_log.PROBLEMS, line))], [])
        self.assertNotIn("DROPPED", self.events())
        self.assertNotIn("attempt ", self.events())

    def test_shut_down_by_the_person_is_not_started_again(self) -> None:
        self.turns(SHUT_DOWN, DESKTOP + ended(12))
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertEqual(self.runs(), 1)
        self.said("session of frank ended: Windows was shut down")
        self.nothing_wrong()

    def test_a_restart_is_waited_for(self) -> None:
        self.turns(RESTART, STARTING, DESKTOP + ended(12))
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertEqual(self.runs(), 3)
        self.said(RESTARTS, "virtual machine ready after ")
        self.assertNotIn("not ready", self.events())
        headings = [heading for heading, _ in self.person.screens]
        self.assertEqual(headings, ["P_TITLE", "P_VMWAIT_T", "P_TITLE", "P_VMWAIT_T", "P_TITLE"])
        self.nothing_wrong()

    def test_one_pc_that_restarts_is_off_for_a_while(self) -> None:
        self.settings(SETUP="workgroup", BROKER="pc.example.test", RDP_AUTH="ntlm")
        self.turns(RESTART, ended(131), ended(131), DESKTOP + ended(12))
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertEqual(self.runs(), 4)
        self.nothing_wrong()

    def test_restarts_are_no_drops_in_a_row(self) -> None:
        self.patch(run, "DROPS", 1)
        self.turns(RESTART, RESTART, RESTART, DESKTOP + ended(12))
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertEqual(self.runs(), 4)
        self.nothing_wrong()

    def test_the_button_ends_the_wait_for_a_restart(self) -> None:
        self.turns(RESTART, DESKTOP + ended(12))
        self.assertEqual(self.sign_in(Person(cancel_on="P_VMWAIT_T")), Result.SIGN_IN)
        self.assertEqual(self.runs(), 1)


class Quality(SessionRoom):
    def test_the_average_is_never_above_the_peak(self) -> None:
        """A real session: the desktop painted before the first line, then 1 kbit/s for 3 minutes."""
        traffic = Traffic()
        for n in range(37):
            traffic.add(5.0 * n, 2_081_250 + 625 * n, 1, udp=True)
        with mock.patch.object(events, "event") as said:
            tell.session_quality("frank", traffic, 180.0)
        self.assertIn(" 1 kbit/s average (peak 1 kbit/s), 3 min, over UDP", json.dumps(said.call_args.args))

    def test_the_report_has_the_same_average(self) -> None:
        said = [wait(5) + alive(received=2_000_000 + n * 6250) for n in range(7)]
        self.turns(DESKTOP + "".join(said) + ended(12))
        self.sign_in()
        found = re.findall(r" ([0-9]+) kbit/s average \(peak ([0-9]+) kbit/s\)", self.events())
        self.assertLessEqual(int(found[0][0]), int(found[0][1]))
        self.assertEqual((self.run_folder / "kiosk.quality").read_text().split()[3], "37500")


if __name__ == "__main__":
    unittest.main()
