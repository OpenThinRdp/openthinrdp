"""A whole sign-in: the attempts made by themselves after a desktop that does not open or a session that drops, their
growing pauses, AUTO_RETRY=off, and the logs of FreeRDP kept."""

import gzip
import json
import os
import re
import time
import unittest
from unittest import mock

from fakes import ANSWERED, CONNECTING, DESKTOP, MACHINE, MOVED, Person, answered, ended, event, wait
from otr import paths
from otr.health import bundle
from otr.net import ports
from otr.session import pace
from otr.session.run import Result
from run_room import PASSWORD, SessionRoom

TIMEOUT = ended(131, "ERRCONNECT_ACTIVATION_TIMEOUT", statuses=0, state="CONNECTION_STATE_CAPABILITIES_EXCHANGE")
# the broker sends the device on to a session host, which does not finish opening the session: an RDS farm in trouble
STUCK_HOST = CONNECTING + ANSWERED + MOVED + answered(MACHINE) + TIMEOUT
# the broker says it boots a virtual machine, then sends the device on
BOOTING = CONNECTING + ANSWERED + event("status", code=0x503) + MOVED + answered(MACHINE) + TIMEOUT
GOOD = DESKTOP + ended(12)
LOST = ended(147, "ERRCONNECT_CONNECT_TRANSPORT_FAILED")
DROP = DESKTOP + wait(30) + LOST
FAILS = CONNECTING + LOST


# LOAD_BALANCE_INFO of a session collection of RDS, and of a pool of virtual machines
COLLECTION = "tsv://MS Terminal Services Plugin.1.Office"
POOL = "tsv://VMResource.1.VDI"
SITE = {"DOMAIN": "example.test", "BROKER": "broker.example.test", "RDP_AUTH": "ntlm"}


class Room(SessionRoom):
    def setUp(self) -> None:
        super().setUp()
        self.settings(**SITE, LOAD_BALANCE_INFO=COLLECTION)

    def pauses(self) -> list[int]:
        return [int(s) for s in re.findall(r"next attempt by itself in (\d+) s", self.events())]

    def assert_growing(self, pauses: list[int]) -> None:
        self.assertEqual(len(pauses), len(pace.PAUSES), pauses)
        for found, usual in zip(pauses, pace.PAUSES):
            self.assertTrue(usual * 0.8 <= found <= usual * 1.2, (found, usual))

    def headings(self) -> list[str]:
        return [heading for heading, _ in self.person.screens]


class SessionHostThatDoesNotOpen(Room):
    def test_paused_attempts_then_said_with_a_way_to_try_again(self) -> None:
        self.turns(STUCK_HOST)
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.assertEqual(self.runs(), 5)
        self.assert_growing(self.pauses())
        self.assertNotIn("P_VMWAIT_T", self.headings())
        self.assertNotIn("is starting", self.events())
        heading, text = self.person.asked[-1]
        self.assertEqual(heading, "E_VM")
        self.assertIn("WHY_ACTIVATION", text)
        self.said("desktop not available for frank after 5 attempts: vm")

    def test_the_time_to_the_next_attempt_is_counted_down_with_a_button(self) -> None:
        self.turns(STUCK_HOST, GOOD)
        self.assertEqual(self.sign_in(), Result.OVER)
        lines = [line for _, screen in self.person.screens for line in screen.said if line.startswith("P_NEXTTRY ")]
        self.assertGreater(len(set(lines)), 15)

    def test_the_button_ends_the_pause(self) -> None:
        self.turns(STUCK_HOST, GOOD)
        self.assertEqual(self.sign_in(Person(cancel_on="E_VM, P_RETRY")), Result.SIGN_IN)
        self.assertEqual(self.runs(), 1)
        self.said("waiting for the next attempt of frank cancelled by the user")

    def test_try_again_asked_at_the_device_starts_over(self) -> None:
        self.turns(*[STUCK_HOST] * 5, GOOD)
        self.assertEqual(self.sign_in(Person(["retry"])), Result.OVER)
        self.assertEqual(self.runs(), 6)

    def test_and_a_broker_that_hangs_before_it_answers(self) -> None:
        self.turns(CONNECTING + TIMEOUT)
        self.patch(ports, "state", mock.AsyncMock(return_value="open"))
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.assertEqual(self.runs(), 5)

    def test_a_vm_the_broker_says_it_boots_is_waited_for_as_before(self) -> None:
        self.turns(BOOTING, BOOTING, BOOTING, GOOD)
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertEqual(self.runs(), 4)
        self.assertEqual(self.pauses(), [])
        self.assertIn("P_VMWAIT_T", self.headings())
        self.said("the virtual machine is starting, waiting (up to 5 min)")
        self.assertNotIn("attempt ", self.events())


class NotASessionCollection(Room):
    """A pool of virtual machines, no collection (one PC, no broker): as before 0.5.1."""

    # as written by hand too: any case, spaces before
    def test_only_a_session_collection_is_paced(self) -> None:
        self.assertTrue(pace.session_hosts("  TSV://ms terminal services plugin.1.Office"))
        self.assertTrue(pace.session_hosts(COLLECTION))
        for other in (POOL, "", "tsv://", "Office"):
            self.assertFalse(pace.session_hosts(other), other)

    def elsewhere(self) -> None:
        for name, settings in (
            ("a pool", {**SITE, "LOAD_BALANCE_INFO": POOL}),
            ("no collection", SITE),
            ("one PC", {"SETUP": "workgroup", "BROKER": "pc.example.test", "RDP_AUTH": "ntlm"}),
        ):
            with self.subTest(name):
                for left in (self.folder / "runs", self.folder / "events", *self.folder.glob("turn.*")):
                    left.unlink(missing_ok=True)
                self.settings(**settings)
                yield name

    def test_a_time_run_out_behind_a_broker_is_a_machine_starting(self) -> None:
        for name in self.elsewhere():
            if name == "one PC":
                continue
            self.turns(STUCK_HOST, STUCK_HOST, STUCK_HOST, GOOD)
            self.assertEqual(self.sign_in(), Result.OVER)
            self.assertEqual((self.runs(), self.pauses()), (4, []))
            self.assertIn("P_VMWAIT_T", self.headings())
            self.said("the virtual machine is starting, waiting (up to 5 min)")

    def test_a_drop_is_reconnected_at_once_again_and_again(self) -> None:
        for _ in self.elsewhere():
            self.turns(*[DROP] * 7, GOOD)
            self.assertEqual(self.sign_in(), Result.OVER)
            self.assertEqual((self.runs(), self.pauses(), self.person.asked), (8, [], []))

    def test_twenty_drops_in_a_row_then_back_to_the_sign_in(self) -> None:
        self.settings(**SITE, LOAD_BALANCE_INFO=POOL)
        self.turns(DROP)
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.assertEqual((self.runs(), self.pauses(), self.person.asked), (21, [], []))
        self.said("too many drops in a row for frank: back to the login")

    def test_the_key_switches_them_off_here_too(self) -> None:
        self.settings(**SITE, LOAD_BALANCE_INFO=POOL, AUTO_RETRY="off")
        self.turns(DROP, GOOD)
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.assertEqual(self.runs(), 1)


class Dropped(Room):
    def test_one_reconnection_at_once_then_the_pauses(self) -> None:
        self.turns(DROP, FAILS)
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.assertEqual(self.runs(), 6)  # the session, one reconnection at once, four paused
        self.assert_growing(self.pauses())
        self.assertEqual(self.person.asked[-1][0], "E_NOTRESTORED - E_BROKER")

    def test_sessions_that_keep_dropping_are_opened_again_more_and_more_slowly(self) -> None:
        self.turns(DROP)
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.assertEqual(self.runs(), 6)
        self.assert_growing(self.pauses())
        self.assertEqual(self.person.asked, [("E_NOTRESTORED", "T_DROPPED")])
        self.said("too many drops in a row for frank")

    def test_asked_at_the_device_it_is_opened_again(self) -> None:
        self.turns(*[DROP] * 6, GOOD)
        self.assertEqual(self.sign_in(Person(["again"])), Result.OVER)
        self.assertEqual(self.runs(), 7)

    def test_a_session_that_lasted_starts_the_count_again(self) -> None:
        lasted = DESKTOP + "".join(wait(50) + event("alive", udp=False, received=1, rtt=1) for _ in range(7)) + LOST
        self.turns(DROP, lasted, GOOD)
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertEqual(self.pauses(), [])

    def test_disconnected_by_an_administrator_is_not_opened_again(self) -> None:
        self.turns(DESKTOP + wait(30) + ended(1), GOOD)
        self.assertEqual(self.sign_in(), Result.ELSEWHERE)
        self.assertEqual(self.runs(), 1)

    def test_and_a_password_refused_at_the_reconnection_is_not_tried_again(self) -> None:
        self.turns(DROP, CONNECTING + ended(134), GOOD)
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.assertEqual(self.runs(), 2)


class SwitchedOff(Room):
    def setUp(self) -> None:
        super().setUp()
        self.settings(**SITE, LOAD_BALANCE_INFO=COLLECTION, AUTO_RETRY="off")

    def test_one_attempt_then_said_with_a_way_to_try_again(self) -> None:
        for name, turn in (
            ("activation timeout", STUCK_HOST),
            ("a VM that boots", BOOTING),
            ("network", FAILS),
            ("a broker waking the VM", CONNECTING + ANSWERED + ended(131, "ERRINFO_CB", info=0x405)),
            ("a broker at work", CONNECTING + ANSWERED + event("status", code=0x401)
             + ended(131, "ERRCONNECT_ACTIVATION_TIMEOUT", statuses=1)),
        ):  # fmt: skip
            with self.subTest(name):
                (self.folder / "runs").unlink(missing_ok=True)
                self.turns(turn, GOOD)
                self.assertEqual(self.sign_in(), Result.SIGN_IN)
                self.assertEqual(self.runs(), 1)
                self.assertEqual(self.pauses(), [])

    def test_the_person_tries_again(self) -> None:
        self.turns(STUCK_HOST, GOOD)
        self.assertEqual(self.sign_in(Person(["retry"])), Result.OVER)
        self.assertEqual(self.runs(), 2)

    def test_a_drop_is_not_opened_again_by_itself(self) -> None:
        self.turns(DROP, GOOD)
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.assertEqual(self.runs(), 1)
        self.assertEqual(self.person.asked, [("E_NOTRESTORED", "T_DROPPED")])
        self.said("AUTO_RETRY is off: session of frank not opened again by itself")

    def test_it_is_when_asked(self) -> None:
        self.turns(DROP, GOOD)
        self.assertEqual(self.sign_in(Person(["again"])), Result.OVER)
        self.assertEqual(self.runs(), 2)

    def test_a_restart_of_windows_goes_back_to_the_sign_in(self) -> None:
        self.turns(DESKTOP + ended(255, info=0x1A), GOOD)
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.assertEqual((self.runs(), self.person.asked), (1, []))


class Archive(Room):
    def setUp(self) -> None:
        super().setUp()
        self.patch(paths, "LOG", self.folder / "log")
        self.logs = self.folder / "log/freerdp"
        self.logs.mkdir(parents=True)
        self.on()

    def on(self, **more: str) -> None:
        self.settings(DOMAIN="example.test", BROKER="broker.example.test", RDP_AUTH="ntlm", **more,
                      RDP_LOG_ARCHIVE="on")  # fmt: skip

    def archived(self) -> list[tuple[dict[str, object], str]]:
        found = []
        for file in sorted(self.logs.glob("*.log.gz")):
            head, _, text = gzip.decompress(file.read_bytes()).decode().partition("\n")
            found.append((json.loads(head), text))
        return found

    def old(self, name: str, days: float, size: int = 10) -> None:
        file = self.logs / f"{name}.log.gz"
        file.write_bytes(os.urandom(size))
        then = time.time() - days * 86400
        os.utime(file, (then, then))

    def test_every_run_without_the_password(self) -> None:
        said = f'echo "password {PASSWORD} and /p:other-secret /gateway:g:gw,p:third"\n'
        self.turns(said + STUCK_HOST, said + GOOD)
        self.sign_in()
        found = self.archived()
        self.assertEqual([(a["attempt"], a["code"]) for a, _ in found], [(1, 131), (2, 12)])
        about, text = found[0]
        self.assertEqual(about["error"], "ERRCONNECT_ACTIVATION_TIMEOUT")
        self.assertEqual((about["broker"], about["reconnection"]), ("broker.example.test", False))
        for key in ("start", "end", "seconds", "server", "computer"):
            self.assertIn(key, about)
        for secret in (PASSWORD, "other-secret", "third"):
            self.assertNotIn(secret, json.dumps(found))
        self.assertIn("(removed)", text)

    def test_off_by_default(self) -> None:
        self.settings(DOMAIN="example.test", BROKER="broker.example.test", RDP_AUTH="ntlm")
        self.turns("echo said\n" + GOOD)
        self.sign_in()
        self.assertEqual(self.archived(), [])

    def test_the_old_ones_go(self) -> None:
        self.on(RDP_LOG_DAYS="7")
        self.old("20200101-000000-1", 8)
        self.old("20200102-000000-1", 6)
        self.turns(GOOD)
        self.sign_in()
        names = sorted(f.name[:8] for f in self.logs.glob("*.log.gz"))
        self.assertEqual((len(names), names[0]), (2, "20200102"))

    def test_and_the_oldest_beyond_the_space(self) -> None:
        self.on(RDP_LOG_MB="10")
        for day in (1, 2, 3):
            self.old(f"2020010{day}-000000-1", 1, 4 * 1024 * 1024)
        self.turns(GOOD)
        self.sign_in()
        names = sorted(f.name[:8] for f in self.logs.glob("*.log.gz"))
        self.assertEqual(names[:-1], ["20200102", "20200103"])

    def test_the_diagnostics_take_them_never_through_a_link(self) -> None:
        self.turns("echo the words of the run\n" + GOOD)
        self.sign_in()
        secret = self.folder / "secret.gz"
        secret.write_bytes(gzip.compress(b"of root"))
        (self.logs / "29990101-000000-1.log.gz").symlink_to(secret)
        found = bundle.kept_logs()
        self.assertEqual(len(found), 1)
        self.assertIn("the words of the run", next(iter(found.values())))


class Pauses(unittest.TestCase):
    def test_spread_by_a_fifth_at_most(self) -> None:
        self.assertEqual([pace.spread(100, chance) for chance in (0, 0.5, 1)], [80, 100, 120])

    def test_one_free_reconnection_then_the_pauses_then_none(self) -> None:
        backoff = pace.Backoff()
        self.assertEqual([backoff.dropped() for _ in range(6)], [0, 30, 60, 120, 300, None])
        backoff.lasted()
        self.assertEqual((backoff.dropped(), backoff.next()), (0, 30))


if __name__ == "__main__":
    unittest.main()
