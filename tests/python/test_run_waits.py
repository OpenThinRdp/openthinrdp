"""The waits of a sign-in come from what is heard: a broker at work, stuck or saying what is wrong, an RD Gateway, a PC
just woken, a VPN not up yet, a machine gone after a drop."""

import json
import re
import unittest
from unittest import mock

from fakes import ANSWERED, CONNECTING, DESKTOP, MACHINE, MOVED, Person, answered, ended, event, wait
from otr import connect, stats, stats_data, stats_log
from otr.freerdp import Who
from otr.net import ports
from otr.session.run import Result
from run_room import SessionRoom

ACTIVATING = "CONNECTION_STATE_CAPABILITIES_EXCHANGE_DEMAND_ACTIVE"
STATUS = event("status", code=0x401) + event("status", code=0x503)
FALLBACK = "second.example.test"
GOOD = DESKTOP + ended(12)


def said_end(code: int, error: str, **more: object) -> str:
    """The "ended" line of a FreeRDP that says more than the old one, and its exit."""
    return event("ended", code=code, error=error, **{"info": 0, "info_name": "", **more}) + f"exit {code}\n"


def quiet(statuses: int, state: str = ACTIVATING) -> str:
    """The time to become active ran out, as a FreeRDP that counts the status PDUs says it."""
    said = said_end(131, "ERRCONNECT_ACTIVATION_TIMEOUT", state=state, statuses=statuses)
    return CONNECTING + ANSWERED + STATUS * bool(statuses) + said


def broker_error(info: int, name: str) -> str:
    return CONNECTING + ANSWERED + ended(131, "ERRINFO_" + name, info=info)


def gateway(error: str, last_error: int = 0) -> str:
    return CONNECTING + said_end(131, error, state="CONNECTION_STATE_NEGO", statuses=0, last_error=last_error)


VM_WAKE = broker_error(0x405, "CB_SESSION_ONLINE_VM_WAKE")


class Room(SessionRoom):
    def headings(self) -> list[str]:
        return [heading for heading, _ in self.person.screens]

    def screen(self) -> str:
        return self.person.asked[-1][1]

    def accesses(self) -> list[tuple[str, str, str]]:
        return [(a["outcome"], a["phase"], a.get("reason", "")) for a in stats_log.accesses(0, False)]


class Broker(Room):
    def test_a_broker_at_work_is_asked_again_at_once_and_nothing_is_counted(self) -> None:
        self.turns(quiet(4), quiet(4), quiet(4), GOOD)
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertEqual(self.runs(), 4)
        self.assertNotIn("attempt ", self.events())
        self.assertEqual(self.events().count("desktop of frank: waiting (BROKER_PREPARING)"), 1)
        self.assertEqual(self.accesses(), [("ok", "desktop", "")])

    def test_five_minutes_without_a_redirect_are_a_failure(self) -> None:
        self.turns(CONNECTING + ANSWERED + STATUS + wait(110) + quiet(4))
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.assertEqual(self.runs(), 3)
        self.assertIn("WHY_BROKER_SLOW", self.screen())
        self.assertIn("LINE_PHASE PH_BROKER BROKER_NOT_READY", self.screen())
        self.assertEqual(self.accesses(), [("failed", "broker", "BROKER_NOT_READY")])

    def test_a_silent_broker_is_left_for_the_fallback(self) -> None:
        self.settings(BROKER="broker.example.test", BROKER_FALLBACK=FALLBACK, DOMAIN="example.test", RDP_AUTH="ntlm")
        self.turns(quiet(0), GOOD)
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertIn(f"/v:{FALLBACK}", self.arguments_of(2))
        self.said("(code 131, broker)", "[phase: broker, reason: BROKER_STUCK]")

    def test_a_silent_broker_with_no_fallback_is_said_at_once(self) -> None:
        self.turns(quiet(0), GOOD)
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.assertEqual(self.runs(), 1)
        self.assertIn("WHY_BROKER_STUCK", self.screen())

    def test_a_vm_on_its_way_is_waited_for_and_not_counted(self) -> None:
        for info, name in ((0x405, "VM_WAKE"), (0x406, "VM_BOOT"), (0x411, "BOOT_TIMEOUT"), (0x402, "LOADING")):
            with self.subTest(name):
                for old in (*self.folder.glob("turn.*"), self.folder / "runs", self.folder / "events"):
                    old.unlink(missing_ok=True)
                self.turns(*[broker_error(info, name)] * 3, GOOD)
                self.assertEqual(self.sign_in(), Result.OVER)
                self.assertEqual(self.runs(), 4)
                self.assertNotIn("attempt ", self.events())

    def test_a_vm_still_on_its_way_after_five_minutes_is_given_up(self) -> None:
        self.turns(VM_WAKE)
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.assertEqual(self.accesses(), [("gave-up", "broker", "CB_SESSION_ONLINE_VM_WAKE")])

    def test_what_the_broker_cannot_do_is_said_at_once(self) -> None:
        for info, name, words in (
            (0x408, "CB_DESTINATION_POOL_NOT_FREE", "WHY_CB_FULL"),
            (0x409, "CB_CONNECTION_CANCELLED", "WHY_CB_CANCELLED"),
            (0x410, "CB_CONNECTION_ERROR_INVALID_SETTINGS", "WHY_CB_SETTINGS"),
            (0x400, "CB_DESTINATION_NOT_FOUND", "WHY_CB_NOT_FOUND"),
        ):
            with self.subTest(name):
                (self.folder / "runs").unlink(missing_ok=True)
                self.turns(broker_error(info, name), GOOD)
                self.assertEqual(self.sign_in(), Result.SIGN_IN)
                self.assertEqual(self.runs(), 1)
                self.assertIn(words, self.screen())

    def test_not_found_is_asked_of_the_fallback_once(self) -> None:
        self.settings(BROKER="broker.example.test", BROKER_FALLBACK=FALLBACK, DOMAIN="example.test", RDP_AUTH="ntlm")
        self.turns(broker_error(0x400, "CB_DESTINATION_NOT_FOUND"))
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.assertEqual(self.runs(), 2)
        self.assertIn(f"/v:{FALLBACK}", self.arguments_of(2))


class OneLongAttempt(Room):
    """A broker that wakes the VM within the attempt: the screen counts the time and says what the broker does."""

    DONE = MOVED + answered(MACHINE) + event("window") + event("channel", name="TextInput_ServerToClientDVC",
                                                                accepted=True) + ended(12)  # fmt: skip

    def screen_lines(self) -> list[str]:
        return [line for heading, screen in self.person.screens if heading == "P_TITLE" for line in screen.said]

    def test_the_time_and_the_phase_of_the_broker(self) -> None:
        said = "".join(event("status", code=code) + wait(8) for code in (0x401, 0x402, 0x501, 0x502, 0x503, 0x504))
        self.turns(CONNECTING + ANSWERED + said + self.DONE)
        self.assertEqual(self.sign_in(), Result.OVER)
        lines = self.screen_lines()
        for words in ("P_BS_FIND", "P_BS_PREPARE", "P_BS_LOAD", "P_BS_WAKE", "P_BS_BOOT", "P_BS_READY"):
            self.assertTrue(any(line.startswith(f"{words}\nP_VMWAIT 0:") and line.endswith(" 5:00") for line in lines),
                            (words, lines))  # fmt: skip
        times = [int(m) for m in re.findall(r"P_VMWAIT 0:(\d\d) 5:00", " ".join(lines))]
        self.assertGreater(len(set(times)), 30)  # second by second
        self.assertEqual(times, sorted(times))

    def test_a_broker_silent_for_five_seconds_is_counted_too(self) -> None:
        self.turns(CONNECTING + ANSWERED + wait(12) + self.DONE)
        self.sign_in()
        self.assertTrue(any(line.startswith("P_VMSTART\nP_VMWAIT 0:1") for line in self.screen_lines()))

    def test_a_quick_sign_in_shows_no_time(self) -> None:
        self.turns(CONNECTING + ANSWERED + self.DONE)
        self.sign_in()
        self.assertNotIn("P_VMWAIT", " ".join(self.screen_lines()))


class Gateway(Room):
    def setUp(self) -> None:
        super().setUp()
        self.settings(BROKER="pc.example.test", SETUP="workgroup", RDP_GATEWAY="gw.example.test", RDP_AUTH="ntlm",
                      WAKE_MAC="02:00:00:00:00:01")  # fmt: skip
        self.diagnose = mock.AsyncMock(return_value="far")
        self.patch(connect, "diagnose", self.diagnose)
        self.patch(ports, "state", mock.AsyncMock(return_value="silent"))

    def test_no_wake_on_lan_and_no_look_at_the_computer(self) -> None:
        self.turns(gateway("ERRCONNECT_CONNECT_TRANSPORT_FAILED"), GOOD)
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertNotIn("P_WAKE_T", self.headings())
        self.assertNotIn("Wake-on-LAN", self.events())
        self.diagnose.assert_not_called()

    def test_a_computer_the_gateway_cannot_reach_is_tried_for_three_minutes(self) -> None:
        for name, said in (
            ("long form", gateway("E_PROXY_TS_CONNECTFAILED", 0x800759DD)),
            ("short form, unnamed", gateway("ERRBASE_UNKNOWN", 0x59DD)),
        ):
            with self.subTest(name):
                (self.folder / "runs").unlink(missing_ok=True)
                self.turns(said)
                self.assertEqual(self.sign_in(), Result.SIGN_IN)
                # one every 15 s; the clock runs SPEED times faster, so on a busy machine each run of the fake FreeRDP
                # takes seconds of it and fewer fit in the three minutes
                self.assertIn(self.runs(), range(7, 14))
                self.assertIn("P_GWWAIT_T", self.headings())
                self.assertIn("LINE_PHASE PH_REACHABLE PROXY_TS_CONNECTFAILED", self.screen())

    def test_and_opens_when_it_answers(self) -> None:
        self.turns(gateway("E_PROXY_TS_CONNECTFAILED"), gateway("E_PROXY_TS_CONNECTFAILED"), GOOD)
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertNotIn("attempt ", self.events())

    def test_a_refusal_of_the_gateway_is_never_tried_again(self) -> None:
        for error, code in (("E_PROXY_NAP_ACCESSDENIED", 0x800759DB), ("ERRBASE_UNKNOWN", 0x59DA)):
            with self.subTest(error):
                (self.folder / "runs").unlink(missing_ok=True)
                self.turns(gateway(error, code), GOOD)
                self.assertEqual(self.sign_in(), Result.SIGN_IN)
                self.assertEqual(self.runs(), 1)


class OnePc(Room):
    def setUp(self) -> None:
        super().setUp()
        self.settings(BROKER="pc.example.test", SETUP="workgroup", RDP_AUTH="ntlm")

    def woken(self, closed_looks: int) -> mock.Mock:
        self.settings(BROKER="pc.example.test", SETUP="workgroup", RDP_AUTH="ntlm", WAKE_MAC="02:00:00:00:00:01")
        magic = mock.Mock(return_value=True)
        self.patch(connect, "magic", magic)
        self.patch(ports, "state", mock.AsyncMock(side_effect=["silent"] * (1 + closed_looks) + ["open"] * 9))
        return magic

    def test_three_packets_then_windows_is_waited_for(self) -> None:
        magic = self.woken(6)
        starting = CONNECTING + ended(131, "ERRCONNECT_TLS_CONNECT_FAILED")
        self.turns(starting, starting, starting, GOOD)
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertEqual((magic.call_count, self.runs()), (3, 4))
        self.assertIn("P_WINSTART_T", self.headings())
        self.assertNotIn("attempt ", self.events())
        self.assertEqual(stats_log.accesses(0, False)[0]["wol"], "yes")

    def test_after_two_minutes_the_failures_count(self) -> None:
        self.woken(0)
        self.turns(CONNECTING + wait(50) + ended(131, "ERRCONNECT_TLS_CONNECT_FAILED"))
        self.patch(connect, "diagnose", mock.AsyncMock(return_value="rdp-answers"))
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.said("attempt 1 for frank", "[phase: security, reason: TLS_CONNECT_FAILED]")

    def test_without_a_mac_one_check_says_it_does_not_answer(self) -> None:
        for name, settings, who in (
            ("workgroup", {"SETUP": "workgroup"}, Who("frank", "secret")),
            ("a PC chosen in a domain", {"SETUP": "domain"}, Who("frank", "secret", "pc.example.test")),
        ):
            with self.subTest(name):
                (self.folder / "runs").unlink(missing_ok=True)
                self.settings(BROKER="pc.example.test", RDP_AUTH="ntlm", **settings)
                self.patch(connect, "diagnose", mock.AsyncMock(return_value="off"))
                self.turns(CONNECTING + ended(141, "ERRCONNECT_CONNECT_FAILED"))
                self.assertEqual(self.sign_in(who=who), Result.SIGN_IN)
                self.assertEqual(self.runs(), 1)
                self.assertIn("LINE_PHASE PH_REACHABLE CONNECT_FAILED", self.screen())


class Vpn(Room):
    def setUp(self) -> None:
        super().setUp()
        self.settings(BROKER="broker.example.test", DOMAIN="example.test", RDP_AUTH="ntlm", VPN="wireguard")

    def test_the_tunnel_is_waited_for_before_the_first_attempt(self) -> None:
        self.patch(connect, "tunnel_up", mock.AsyncMock(side_effect=[False, False, True]))
        self.turns(GOOD)
        self.assertEqual(self.sign_in(), Result.OVER)
        self.said("the VPN is not up yet", "VPN up after ")
        said = [line for _, screen in self.person.screens for line in screen.said]
        self.assertIn("P_VPNWAIT\nP_VMWAIT 0:02 1:00", said)
        self.assertEqual(stats_log.accesses(0, False)[0]["via"], "broker+vpn")

    def test_a_tunnel_that_stays_down_is_the_reason(self) -> None:
        self.patch(connect, "tunnel_up", mock.AsyncMock(return_value=False))
        self.patch(connect, "diagnose", mock.AsyncMock(return_value="name"))
        self.turns(CONNECTING + ended(140, "ERRCONNECT_DNS_NAME_NOT_FOUND"))
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.said("VPN still down after 6", "[phase: network, reason: VPN_DOWN]")
        self.assertIn("WHY_VPN", self.screen())


class Dropped(Room):
    DROP = DESKTOP + wait(30) + ended(147, "ERRCONNECT_CONNECT_TRANSPORT_FAILED")

    def test_a_machine_that_is_gone_is_not_started_again_by_itself(self) -> None:
        self.patch(ports, "state", mock.AsyncMock(return_value="silent"))
        self.turns(self.DROP, GOOD)
        self.assertEqual(self.sign_in(Person(["back"])), Result.SIGN_IN)
        self.assertEqual(self.runs(), 1)
        self.assertEqual(self.person.asked, [("E_NOTRESTORED", "T_GONE")])

    def test_it_is_when_the_person_asks(self) -> None:
        self.patch(ports, "state", mock.AsyncMock(return_value="silent"))
        self.turns(self.DROP, GOOD)
        self.assertEqual(self.sign_in(Person(["again"])), Result.OVER)
        self.assertEqual(self.runs(), 2)

    def test_one_that_answers_is_opened_again_without_asking(self) -> None:
        self.turns(self.DROP, GOOD)
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertEqual((self.runs(), self.person.asked), (2, []))
        self.assertEqual([a["reconnection"] for a in stats_log.accesses(0, False)], ["no", "yes"])


class Sent(Room):
    """The event of an access: what it holds, at which level, and never a name or an address."""

    def refused(self) -> None:
        said = said_end(134, "ERRCONNECT_LOGON_FAILURE", state="CONNECTION_STATE_NLA", statuses=0, ntstatus=0xC000006D)
        self.turns(CONNECTING + wait(3) + ANSWERED + wait(2) + said)
        self.sign_in()

    def data(self) -> stats_data.Data:
        self.patch(stats_data.Data, "base", lambda _self, name: [(name, "version", "0.5.0")])
        self.patch(stats_data.Stamps, "memory", self.folder / "stamps")
        return stats_data.Data(printing=True)

    def test_what_the_event_holds(self) -> None:
        self.refused()
        self.turns(GOOD)
        self.sign_in()
        sent = json.loads(stats.request(self.data().accesses("full"), "id"))["batch"]
        self.assertEqual([each["event"] for each in sent], ["otr_access", "otr_access"])
        found = sent[0]["properties"]
        expected = {
            "via": "broker", "phase": "login", "outcome": "failed", "reason": "LOGON_FAILURE",
            "ntstatus": "0xc000006d", "statuses": 0, "attempts": 1, "wol": "no", "reconnection": "no",
        }  # fmt: skip
        self.assertEqual({key: found[key] for key in expected}, expected)
        self.assertGreaterEqual(found["s_login"], 1)
        self.assertNotIn("reason", sent[1]["properties"])
        text = json.dumps(sent)
        for secret in ("frank", "example.test", "192.0.2", "S3cret"):
            self.assertNotIn(secret, text)

    def test_the_levels(self) -> None:
        self.refused()
        self.turns(GOOD)
        self.sign_in()
        for level, outcomes in (("full", ["failed", "ok"]), ("errors", ["failed"]), ("off", [])):
            with self.subTest(level):
                found = [value for _, key, value in self.data().accesses(level) if key == "outcome"]
                self.assertEqual(found, outcomes)

    def test_a_line_that_is_not_of_ours_sends_nothing(self) -> None:
        line = "2026-12-27 10:00:00 access: via=direct phase=login outcome=failed reason=frank@example.test\n"
        (self.folder / "events").write_text(line)
        self.assertEqual(stats_log.accesses(0, False), [])


if __name__ == "__main__":
    unittest.main()
