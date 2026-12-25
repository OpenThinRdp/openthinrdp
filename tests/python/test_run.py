"""A whole sign-in: FreeRDP's end, what is tried again, what the person and the events are told."""

import asyncio
import time
import unittest
from collections.abc import Callable, Coroutine
from pathlib import Path
from unittest import mock

from fakes import ANSWERED, CONNECTING, DESKTOP, Clock, Device, Person, Uevents, alive, ended, wait
from otr import client, connect
from otr.freerdp import Who
from otr.session import shell_seen
from otr.session.run import Kept, Result, session
from otr.net import ports

PASSWORD = "S3cret pass|w"


class Session(Device):
    beside: Callable[[], Coroutine[None, None, None]] | None = None

    def sign_in(self, person: Person | None = None, who: Who | None = None, kept: Kept | None = None) -> Result:
        self.person = person or Person()
        self.kept = kept or Kept()

        async def run() -> Result:
            Uevents.changed = asyncio.Queue()
            self.reading = asyncio.ensure_future(self.beside()) if self.beside else None
            async with asyncio.timeout(3000):
                return await session(who or Who("frank", PASSWORD), self.desk(), self.person, self.kept)

        with asyncio.Runner(loop_factory=Clock) as runner:
            return runner.run(run())

    def said(self, *texts: str) -> None:
        for text in texts:
            self.assertIn(text, self.events())

    def test_signed_out_from_windows(self) -> None:
        self.turns(f"cp $FAKE/run/kiosk.user $FAKE/user\n{DESKTOP}{wait(1)}{ended(12)}")
        self.assertEqual(self.sign_in(), Result.OVER)
        self.said(
            "session of frank opened (broker broker.example.test)",
            "sign-in of frank: ",
            "desktop of frank ready ",
            "session of frank ended after ",
            "(user disconnect or sign out, code 12)",
        )
        self.assertIn(f"/p:{PASSWORD}", self.arguments_of(1))
        self.assertEqual((self.folder / "user").read_text(), "frank\n")
        self.assertFalse((self.run_folder / "kiosk.user").exists())
        self.assertEqual((self.run_folder / "kiosk.vm").read_text(), "192.0.2.1:3389\n")
        self.assertNotIn(PASSWORD, self.events())

    def test_the_scripts_of_the_session_are_asked_of_root(self) -> None:
        self.settings(DOMAIN="example.test", BROKER="broker.example.test", RDP_AUTH="ntlm", SCRIPT_END="out")
        self.turns(DESKTOP + wait(30) + ended(147, "ERRCONNECT_CONNECT_TRANSPORT_FAILED"), DESKTOP + ended(12))
        self.assertEqual(self.sign_in(), Result.OVER)
        opened = ("script.session", {"user": "frank", "computer": "vm1.example.test"})
        asked = [a for a in self.asked if a[0].startswith("script.")]
        self.assertEqual(asked, [opened, opened, ("script.end", {"code": "12"})])

    def test_without_scripts_nothing_is_asked(self) -> None:
        self.turns(DESKTOP + ended(12))
        self.sign_in()
        self.assertEqual([a for a in self.asked if a[0].startswith("script.")], [])

    def test_a_refused_password_is_never_tried_again(self) -> None:
        for code, word in ((134, "INVALID"), (135, "LOCKED"), (148, "EXPIRED")):
            with self.subTest(code):
                (self.folder / "runs").unlink(missing_ok=True)
                self.turns(CONNECTING + ended(code))
                self.assertEqual(self.sign_in(), Result.SIGN_IN)
                self.assertEqual((self.runs(), self.person.asked), (1, [("", f"C_{word}")]))
                self.assertIn(("password.forget", {}), self.asked)

    def test_a_password_with_a_line_break_is_not_given(self) -> None:
        self.turns(ended(0))
        self.assertEqual(self.sign_in(who=Who("frank", "a\nb")), Result.SIGN_IN)
        self.assertEqual(self.runs(), 0)
        self.said("cannot be given to FreeRDP", "sign-in refused for frank (code 134)")

    def test_a_drop_is_opened_again(self) -> None:
        self.turns(DESKTOP + wait(30) + ended(147, "ERRCONNECT_CONNECT_TRANSPORT_FAILED"), DESKTOP + ended(12))
        self.assertEqual(self.sign_in(), Result.OVER)
        self.said(
            "session of frank DROPPED after ",
            "(network lost, code 147): reconnecting - ERRCONNECT_CONNECT_TRANSPORT_FAILED",
            ", reconnection",
        )

    def test_taken_by_another_device(self) -> None:
        self.turns(DESKTOP + ended(5))
        self.assertEqual(self.sign_in(), Result.ELSEWHERE)
        self.assertEqual(self.runs(), 1)
        self.said("session of frank taken over by another device after ")

    def test_ended_on_the_device(self) -> None:
        cases = (
            ("kiosk.disconnect", Result.SIGN_IN, "disconnected from the manager"),
            ("kiosk.userclose", Result.OVER, "closed on the device with the key"),
        )
        for flag, result, text in cases:
            with self.subTest(flag):
                self.turns(f"{DESKTOP}touch $FAKE/run/{flag}\n{ended(0)}")
                self.assertEqual(self.sign_in(), result)
                self.said(text)
                self.assertFalse((self.run_folder / flag).exists())

    def test_cancel_while_it_connects(self) -> None:
        self.turns(CONNECTING + "exec sleep 30\n")
        self.assertEqual(self.sign_in(Person(cancel_on="P_TITLE")), Result.SIGN_IN)
        self.said("connection of frank cancelled with the button after ")
        self.assertEqual(self.person.asked, [])

    def test_the_button_of_a_wait_goes_back_to_the_sign_in(self) -> None:
        self.turns(CONNECTING + ANSWERED + ended(131))
        with self.subTest("the machine"):
            self.assertEqual(self.sign_in(Person(cancel_on="P_VMWAIT_T")), Result.SIGN_IN)
            self.said("waiting for the desktop of frank after 0 min cancelled by the user")
        with self.subTest("the network"):
            before = self.runs()
            connect.lacking.return_value = "cable"  # type: ignore[attr-defined]
            self.assertEqual(self.sign_in(Person(cancel_on="P_NETWAIT_T")), Result.SIGN_IN)
            self.said(
                "cable connected, no address yet: frank waits for the network up to 2 min", "s cancelled by the user"
            )
            self.assertEqual(self.runs(), before)
        self.assertNotIn("desktop not available", self.events())

    def test_devices_being_held_when_it_is_cancelled_are_given_back(self) -> None:
        self.plug_scale()
        order: list[str] = []

        person = Person(cancel_on="P_TITLE")

        def slow(operation: str, **fields: object) -> client.Answer:
            if operation == "usb.hold":  # the button is pressed in the middle of it
                end = time.monotonic() + 10
                while not any(screen.cancelled.is_set() for _, screen in person.screens) and time.monotonic() < end:
                    time.sleep(0.01)
            order.append(operation)
            return client.Answer()

        self.patch(client, "ask", slow)
        self.assertEqual(self.sign_in(person), Result.SIGN_IN)
        self.assertEqual((order, self.runs()), (["usb.hold", "usb.release"], 0))

    def test_a_freerdp_that_says_nothing_still_ends_as_a_session(self) -> None:
        self.turns(wait(100) + "exit 12\n")
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertEqual((self.runs(), self.person.asked), (1, []))

    def plug_scale(self) -> Path:
        device = self.folder / "sys/bus/usb/devices/1-1"
        device.mkdir(parents=True)
        (device / "idVendor").write_text("abcd\n")
        (device / "idProduct").write_text("0001\n")
        (self.folder / "held").write_text("held\n")
        return device

    def test_no_desktop_in_time(self) -> None:
        self.turns(CONNECTING + "exec sleep 30\n")
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.said("connection of frank: no desktop after 150 s, stopped")
        self.assertEqual((self.runs(), self.person.asked), (1, [("", "E_TIMEOUT 150")]))

    def test_a_silent_freerdp_is_killed_and_the_session_opened_again(self) -> None:
        self.turns(DESKTOP + "exec sleep 30\n", DESKTOP + ended(12))
        self.assertEqual(self.sign_in(), Result.OVER)
        self.said(
            "watchdog: FreeRDP of frank said nothing for 60 s, killed",
            "(killed (watchdog or kill -9), code 137): reconnecting",
        )
        self.assertIn(" FreeRDP ", (self.folder / "session-hang.log").read_text())

    def test_a_freerdp_stuck_after_its_end_is_killed_and_the_end_stands(self) -> None:
        # it says the end before it disconnects: the user who signed out must not be signed in again
        self.turns(DESKTOP + ended(12).replace("exit 12\n", "exec sleep 30\n"))
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertEqual(self.runs(), 1)
        self.said(
            "watchdog: FreeRDP of frank said nothing for 60 s, killed",
            "(user disconnect or sign out, code 12)",
        )
        self.assertIn(" FreeRDP ", (self.folder / "session-hang.log").read_text())

    def test_a_badge_shown_leaves_the_session(self) -> None:
        self.turns(f"{DESKTOP}{wait(5)}touch $FAKE/tap\nexec sleep 30\n")
        self.tap_when(self.folder / "tap")
        self.assertEqual(self.sign_in(who=Who("frank", PASSWORD, kind="password", person="7")), Result.BADGE)
        self.said("left the device after ", ": a badge was shown")
        self.assertEqual(self.badges.qsize(), 1)  # left for the sign-in screen
        self.assertNotIn("password.keep", [operation for operation, _ in self.asked])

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

    def tap_when(self, flag: Path) -> None:
        """A badge is shown once FreeRDP has made FLAG."""

        async def reader() -> None:
            while not flag.exists():
                await asyncio.sleep(1)
            self.badges.put_nowait("1234")

        self.beside = reader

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

    def test_udp_only_through_a_gateway_is_tcp(self) -> None:
        self.settings(
            DOMAIN="example.test",
            BROKER="broker.example.test",
            RDP_AUTH="ntlm",
            TRANSPORT="udp",
            RDP_GATEWAY="gw.example.test",
        )
        self.turns(f"{DESKTOP}{wait(20)}{alive()}{wait(5)}{ended(12)}")
        self.assertEqual(self.sign_in(), Result.OVER)
        self.said("TRANSPORT=udp with an RD Gateway: TCP used")
        self.assertIn("-multitransport", self.arguments_of(1))

    def udp_goes_silent(self, machine: str) -> str:
        """The second session, after the first one ended by its silent UDP tunnel: how it asks for UDP."""
        self.patch(ports, "state", mock.AsyncMock(return_value=machine))
        broke = 'echo "[WARN] - the UDP tunnel broke down, ending the connection" >> $FAKE/run/kiosk.log\n'
        self.turns(DESKTOP + alive(udp=True) + broke + ended(147), DESKTOP + ended(12))
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertIn("/multitransport:udp", self.arguments_of(1))
        return self.arguments_of(2)

    def test_after_udp_broke_down_tcp_until_the_restart(self) -> None:
        self.assertNotIn("/multitransport:udp", self.udp_goes_silent("open"))
        self.said("watchdog: FreeRDP received nothing over UDP")
        self.assertTrue((self.run_folder / "kiosk.log.prev").is_file())

    def test_a_network_that_was_gone_says_nothing_of_udp(self) -> None:
        self.assertIn("/multitransport:udp", self.udp_goes_silent("silent"))
        self.assertNotIn("watchdog", self.events())
        self.said("session of frank DROPPED after ")

    def test_usb_devices_wait_for_the_desktop_and_a_new_webcam_reopens(self) -> None:
        device = self.plug_scale()
        self.turns(
            DESKTOP + f"for i in $(seq 40); do {wait(5).strip()}; {alive().strip()}; done\n", DESKTOP + ended(12)
        )

        async def webcam() -> None:
            await asyncio.sleep(30)
            camera = device / "1-1:1.0"
            (self.folder / "uvcvideo").mkdir()
            camera.mkdir()
            (camera / "bInterfaceClass").write_text("0e\n")
            (camera / "driver").symlink_to(self.folder / "uvcvideo")
            Uevents.changed.put_nowait(None)

        class Changing(Uevents):
            def __init__(self, subsystem: str) -> None:
                self.task = asyncio.ensure_future(webcam())

        from otr import uevents

        self.patch(uevents, "Changes", Changing)
        self.assertEqual(self.sign_in(), Result.OVER)
        self.assertEqual(self.asked[:2], [("usb.hold", {"ids": ["abcd:0001"]}), ("usb.release", {})])
        self.assertEqual(self.person.toasts, ["CAM_RECONNECT"])
        self.said("webcams changed ( to 1-1 abcd:0001), opened again", "session of frank opened again after ")
        self.assertNotIn("DROPPED", self.events())  # opened again on purpose: not counted as a drop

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
