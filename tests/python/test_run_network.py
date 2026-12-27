"""A whole sign-in: FreeRDP's end, what is tried again, what the person and the events are told."""

import unittest
from unittest import mock

from fakes import ANSWERED, CONNECTING, DESKTOP, Person, alive, ended, wait
from otr import connect
from otr.freerdp import Who
from otr.net import ports
from otr.session import shell_seen
from otr.session.run import Result
from run_room import PASSWORD, SessionRoom


class Network(SessionRoom):
    def test_the_brokers_in_turn_then_said(self) -> None:
        self.settings(
            DOMAIN="example.test", BROKER="broker.example.test", BROKER_FALLBACK="b2.example.test", RDP_AUTH="ntlm"
        )
        self.port_is("open")
        self.turns(CONNECTING + ended(131))
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.assertEqual(
            [self.arguments_of(n)[0] for n in (1, 2, 3)],
            ["/v:broker.example.test", "/v:broker.example.test", "/v:b2.example.test"],
        )
        self.said(
            "attempt 1 for frank on broker.example.test failed after ",
            "(code 131, broker): ",
            "connection check of broker.example.test: rdp-answers",
            "desktop not available for frank after 8 attempts: broker (rdp-answers)",
        )
        self.assertEqual([heading for heading, _ in self.person.asked], ["E_BROKER"])

    def test_nobody_there_leaves_the_session(self) -> None:
        self.settings(DOMAIN="example.test", BROKER="broker.example.test", RDP_AUTH="ntlm", SIGNIN_LOCK="2")
        self.turns(DESKTOP + "exec sleep 30\n")
        self.idle = 120
        self.assertEqual(self.sign_in(who=Who("frank", PASSWORD, kind="password", person="7")), Result.SIGN_IN)
        self.said("left the device after ", "2 minutes without keyboard and mouse")

    def port_is(self, state: str) -> None:
        async def diagnose(server: str) -> str:
            return "rdp-answers" if state == "open" else "off"

        self.patch(connect, "diagnose", diagnose)

    def test_one_pc_that_is_off_has_the_help_at_once(self) -> None:
        self.settings(SETUP="workgroup", BROKER="pc.example.test", RDP_AUTH="ntlm")
        self.port_is("off")
        self.turns(ended(131), DESKTOP + ended(12))
        self.assertEqual(self.sign_in(Person(["retry"])), Result.OVER)
        self.said(
            "connection check of pc.example.test: off",
            "after 1 attempts",
            "connection help shown (connect): off",
            "connection help: trying again",
            "connected after the connection help (off)",
        )
        self.assertEqual(self.person.asked[0][0], "HX_OFF_T pc.example.test")

    def test_a_machine_that_restarts_is_waited_for(self) -> None:
        refusal = CONNECTING + ANSWERED + ended(131)
        self.turns(refusal, refusal, refusal, DESKTOP + ended(12))
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertEqual(self.events().count("waiting up to 20 min"), 1)
        self.said("the broker answered, the virtual machine was not ready")
        self.assertIn("P_VMWAIT_T", [heading for heading, _ in self.person.screens])

    def test_udp_only_without_a_tunnel_is_udp_blocked(self) -> None:
        self.settings(DOMAIN="example.test", BROKER="broker.example.test", RDP_AUTH="ntlm", TRANSPORT="udp")
        self.turns(f"{DESKTOP}for i in 1 2 3 4 5 6; do {wait(5).strip()}; {alive().strip()}; done\nexec sleep 30\n")
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.assertEqual(self.runs(), 3)
        self.said(
            "UDP only: the session of frank runs without UDP, closed",
            "desktop not available for frank after 3 attempts: udp",
        )
        self.assertEqual(self.person.asked[0][0], "E_UDP")
        self.assertIn("/multitransport:udp", self.arguments_of(1))

    def udp_goes_silent(self, machine: str, person: Person | None = None) -> list[str]:
        """The second session, after the first one ended by its silent UDP tunnel: how it asks for UDP."""
        self.patch(ports, "state", mock.AsyncMock(return_value=machine))
        self.turns("echo tunnel; " + DESKTOP + alive(udp=True) + ended(147, udp_broke=True), DESKTOP + ended(12))
        self.assertEqual(self.sign_in(person), Result.OVER)
        self.assertIn("/multitransport:udp", self.arguments_of(1))
        return self.arguments_of(2)

    def test_udp_broken_through_a_gateway_is_tcp_though_the_machine_is_behind_it(self) -> None:
        self.settings(RDP_GATEWAY="gw.example.test")

        async def only_the_gateway(host: str, port: int, wait: float) -> str:
            return "open" if (host, port) == ("gw.example.test", 443) else "silent"

        self.patch(ports, "state", only_the_gateway)
        self.turns("echo tunnel; " + DESKTOP + alive(udp=True) + ended(147, udp_broke=True), DESKTOP + ended(12))
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertIn("-multitransport", self.arguments_of(2))

    def test_after_udp_broke_down_tcp_until_the_restart(self) -> None:
        self.assertNotIn("/multitransport:udp", self.udp_goes_silent("open"))
        self.said("watchdog: FreeRDP received nothing over UDP")
        self.assertTrue((self.run_folder / "kiosk.log.prev").is_file())

    def test_a_network_that_was_gone_says_nothing_of_udp(self) -> None:
        # the machine is gone too: the person asks for it again
        self.assertIn("/multitransport:udp", self.udp_goes_silent("silent", Person(["again"])))
        self.assertNotIn("watchdog", self.events())
        self.said("session of frank DROPPED after ")

    def test_a_desktop_that_cannot_be_noted_does_not_end_the_session_in_error(self) -> None:
        self.patch(shell_seen, "_file", lambda: self.folder / "no/such/file")
        self.turns(DESKTOP + ended(12))
        self.assertEqual(self.sign_in(), Result.OVER)

    def test_the_quality_of_a_session(self) -> None:
        self.turns(DESKTOP + "".join(wait(5) + alive(received=n * 100000, udp=True) for n in range(7)) + ended(12))
        self.sign_in()
        self.said("session quality of frank: latency 10.0 ms (max 10.0 ms), ", "over UDP")
        self.assertEqual((self.run_folder / "kiosk.quality").read_text().split()[:4], ["7", "700", "100", "600000"])


if __name__ == "__main__":
    unittest.main()
