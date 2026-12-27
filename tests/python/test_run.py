"""A whole sign-in: FreeRDP's end, what is tried again, what the person and the events are told."""

import unittest

from fakes import ANSWERED, CONNECTING, DESKTOP, Person, ended, wait
from otr import client, connect
from otr.freerdp import Who
from otr.session.run import Result
from run_room import PASSWORD, SessionRoom


class Session(SessionRoom):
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

    def remembered(self, kept: str) -> None:
        """What otrd answers when asked for the password remembered: "user<TAB>password"."""
        answer = client.Answer(lines=kept.splitlines())

        def ask(operation: str, **fields: object) -> client.Answer:
            self.otrd(operation, **fields)
            return answer

        self.patch(client, "ask", ask)

    def test_a_refused_password_is_never_tried_again(self) -> None:
        self.remembered(f"frank\t{PASSWORD}")
        for code, word in ((134, "INVALID"), (135, "LOCKED"), (148, "EXPIRED")):
            with self.subTest(code):
                (self.folder / "runs").unlink(missing_ok=True)
                self.turns(CONNECTING + ended(code))
                self.assertEqual(self.sign_in(), Result.SIGN_IN)
                self.assertEqual((self.runs(), self.person.asked), (1, [("", f"C_{word}")]))
                self.assertIn(("password.forget", {}), self.asked)

    def test_only_the_password_remembered_refused_for_its_user_is_forgotten(self) -> None:
        self.turns(CONNECTING + ended(132))
        for kept, forgotten in (
            (f"frank\t{PASSWORD}", True),
            (f"EXAMPLE\\Frank\t{PASSWORD}", True),
            (f"frank@example.test\t{PASSWORD}", True),
            (f"till\t{PASSWORD}", False),
            ("frank\tanother one", False),
            ("", False),
        ):
            with self.subTest(kept):
                self.asked.clear()
                self.remembered(kept)
                self.sign_in()
                self.assertEqual(("password.forget", {}) in self.asked, forgotten)

    def test_the_wait_for_a_cable_has_a_way_back(self) -> None:
        connect.lacking.return_value = "none"  # type: ignore[attr-defined]  # a mock stands there
        person = Person(["cancel"])
        self.assertEqual(self.sign_in(person), Result.SIGN_IN)
        self.assertEqual((len(person.asked), self.runs()), (1, 0))
        self.said("waiting for the network cancelled by the user after attempt 1")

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

    def test_disconnected_from_the_manager(self) -> None:
        self.turns(f"{DESKTOP}touch $FAKE/run/kiosk.disconnect\n{ended(0)}")
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.said("disconnected from the manager")
        self.assertFalse((self.run_folder / "kiosk.disconnect").exists())

    def test_closed_with_the_key_of_the_site(self) -> None:
        self.turns(DESKTOP + ended(0, by="key"))
        self.assertEqual(self.sign_in(), Result.OVER)
        self.said("closed on the device with the key")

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
            connect.lacking.return_value = "cable"  # type: ignore[attr-defined]  # a mock stands there
            self.assertEqual(self.sign_in(Person(cancel_on="P_NETWAIT_T")), Result.SIGN_IN)
            self.said(
                "cable connected, no address yet: frank waits for the network up to 2 min", "s cancelled by the user"
            )
            self.assertEqual(self.runs(), before)
        self.assertNotIn("desktop not available", self.events())

    def test_no_desktop_in_time(self) -> None:
        self.turns(CONNECTING + "exec sleep 30\n")
        self.assertEqual(self.sign_in(), Result.SIGN_IN)
        self.said("connection of frank: no desktop after 150 s, stopped")
        said = "E_TIMEOUT 150\nLINE_PHASE PH_REACHABLE NO_DESKTOP"
        self.assertEqual((self.runs(), self.person.asked), (1, [("", said)]))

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


if __name__ == "__main__":
    unittest.main()
