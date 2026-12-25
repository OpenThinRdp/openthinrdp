"""The session: where it is, from the lines of FreeRDP, and what its end means."""

import asyncio
import json
import unittest

from otr.session.after import RESTARTING, SHUTTING_DOWN, Attempt, Hand, Memory, Next, Outcome, Step, judge
from otr.session.progress import End, Progress, Stage


def told(*events: dict[str, object]) -> Progress:
    """One line a second."""
    p = Progress(0.0)
    for second, event in enumerate(events, 1):
        p.line(json.dumps(event), float(second))
    return p


def to(name: str) -> dict[str, object]:
    return {"event": "connecting", "server": name, "port": 3389}


ANSWERED: dict[str, object] = {"event": "answered"}
WINDOW: dict[str, object] = {"event": "window"}


def alive(received: int, rtt: int, *, udp: bool = False) -> dict[str, object]:
    return {"event": "alive", "udp": udp, "received": received, "sent": 0, "rtt": rtt, "bandwidth": 0}


class Reading(unittest.TestCase):
    def test_from_the_broker_to_the_desktop(self) -> None:
        p = told(
            to("broker"),
            ANSWERED,
            to("vm1"),
            ANSWERED,
            WINDOW,
            {"event": "channel", "name": "rdpsnd", "accepted": True},
            {"event": "channel", "name": "TextInput_ServerToClientDVC", "accepted": False},
        )
        self.assertEqual((p.stage, p.server), (Stage.DESKTOP, ("vm1", 3389)))
        self.assertEqual(
            [p.reached[s] for s in (Stage.ANSWERED, Stage.MOVED, Stage.WINDOW, Stage.DESKTOP)], [2.0, 3.0, 5.0, 7.0]
        )

    def test_one_pc_never_moves(self) -> None:
        p = told(to("pc1"), to("pc1"), ANSWERED, to("pc1"), WINDOW)
        self.assertEqual((p.reached[Stage.MOVED], p.reached[Stage.WINDOW]), (5.0, 5.0))

    def test_how_it_ended(self) -> None:
        p = told({"event": "ended", "code": 255, "error": "E", "info": SHUTTING_DOWN, "info_name": "I"})
        self.assertEqual(p.end, End(255, SHUTTING_DOWN, "E", "I"))

    def test_silence_counts_from_the_window_on(self) -> None:
        self.assertEqual(told(to("a")).silent(100), 0)
        self.assertEqual(told(to("a"), WINDOW, alive(0, 1)).silent(63), 60)

    def test_what_a_newer_freerdp_says_is_no_error(self) -> None:
        p = told({"event": "new", "x": 1}, {"event": "window", "more": 1}, {"event": "alive", "udp": "?"})
        for line in ("", "no", "[]", "{", '"window"'):
            p.line(line, 9.0)
        self.assertEqual((p.stage, p.heard, p.end), (Stage.WINDOW, 9.0, None))

    def test_the_traffic(self) -> None:
        t = told(alive(1000, 10), alive(126000, 30, udp=True), alive(127000, 0)).traffic
        self.assertEqual(
            (t.samples, t.delay_total, t.delay_most, t.received, t.peak, t.udp), (2, 40, 30, 127000, 1000, True)
        )


class Ended(unittest.TestCase):
    """The rules on the cases seen on real servers. The whole table was compared with the old rules, case by case
    (80000)."""

    def next(
        self,
        code: int,
        stage: Stage = Stage.WINDOW,
        seconds: float = 600,
        *,
        memory: Memory | None = None,
        info: int = 0,
        error: str = "",
        there: bool = False,
        **facts: object,
    ) -> Next:
        async def still_there() -> bool:
            return there

        return asyncio.run(
            judge(Attempt(End(code, info, error), stage, seconds, **facts), memory or Memory(), 1000.0, still_there)
        )  # type: ignore[arg-type]

    def test_a_session(self) -> None:
        for code, info, there, outcome in (
            (12, 0, False, Outcome.OVER),
            (147, 0, False, Outcome.DROPPED),
            (137, 0, False, Outcome.DROPPED),
            (255, SHUTTING_DOWN, False, Outcome.OVER),
            (255, RESTARTING, False, Outcome.DROPPED),
            (5, 0, False, Outcome.ELSEWHERE),
            (1, 0, True, Outcome.ELSEWHERE),
            (1, 0, False, Outcome.OVER),
        ):
            self.assertIs(self.next(code, info=info, there=there).do, outcome, (code, info, there))

    def test_every_exit_code_and_what_follows_it(self) -> None:
        """One row a code, written here on its own: a refused password tried again locks the account."""
        refused = {
            132: "INVALID",
            134: "INVALID",
            135: "LOCKED",
            148: "EXPIRED",
            149: "EXPIRED",
            151: "DISABLED",
            152: "EXPIRED",
            154: "INVALID",
            155: "DENIED",
            156: "DENIED",
            157: "DISABLED",
            158: "DENIED",
            159: "DENIED",
        }
        # ended on purpose (1: the machine no longer answers), taken by another device; every other code: dropped
        other = {
            0: Outcome.OVER,
            1: Outcome.OVER,
            2: Outcome.OVER,
            3: Outcome.OVER,
            5: Outcome.ELSEWHERE,
            11: Outcome.OVER,
            12: Outcome.OVER,
        }
        for code in range(256):
            then = self.next(code)
            if code in refused:
                self.assertEqual(then, Next(Outcome.REFUSED, f"code {code}", refused[code]), code)
            else:
                self.assertEqual(then, Next(other.get(code, Outcome.DROPPED)), code)

    def test_a_refused_password_is_never_tried_again(self) -> None:
        for stage in Stage:
            self.assertEqual(
                self.next(134, stage, 1, memory=Memory(waiting=True)), Next(Outcome.REFUSED, "code 134", "INVALID")
            )

    def test_the_hand_on_the_device_comes_first(self) -> None:
        for hand, outcome in (
            (Hand.CANCEL, Outcome.SIGN_IN),
            (Hand.MANAGER, Outcome.SIGN_IN),
            (Hand.KEY, Outcome.OVER),
            (Hand.TIMEOUT, Outcome.STOPPED),
            (Hand.AGAIN, Outcome.DROPPED),
            (Hand.STUCK, Outcome.DROPPED),
        ):
            self.assertIs(self.next(134, hand=hand).do, outcome, hand)
        self.assertIs(self.next(145, error="ERRCONNECT_CONNECT_CANCELLED", close_button=True).do, Outcome.OVER)
        self.assertIs(self.next(145, error="ERRCONNECT_CONNECT_CANCELLED").do, Outcome.DROPPED)

    def test_a_machine_that_restarts_is_waited_for(self) -> None:
        memory = Memory()
        steps = [self.next(131, Stage.ANSWERED, 3, memory=memory) for _ in range(3)]
        self.assertEqual([s.do for s in steps], [Step.RETRY, Step.WAIT, Step.WAIT])
        self.next(147, Stage.DESKTOP, memory=memory)
        self.assertEqual(memory, Memory())

    def test_closed_before_the_desktop_three_times_then_it_is_obeyed(self) -> None:
        memory = Memory()
        does = [self.next(1, seconds=75, memory=memory, knows_desktop=True).do for _ in range(4)]
        self.assertEqual(does, [Step.WAIT] * 3 + [Outcome.OVER])

    def test_without_udp_said_at_the_third(self) -> None:
        memory = Memory()
        does = [self.next(137, hand=Hand.NO_UDP, memory=memory).do for _ in range(3)]
        self.assertEqual(does, [Step.RETRY, Step.RETRY, Step.GIVE_UP])

    def test_why_there_is_no_desktop(self) -> None:
        for code, stage, problem in (
            (140, Stage.STARTED, "dns"),
            (141, Stage.STARTED, "broker"),
            (131, Stage.ANSWERED, "vm"),
            (200, Stage.STARTED, "other"),
        ):
            self.assertEqual(self.next(code, stage, 3).problem, problem)


if __name__ == "__main__":
    unittest.main()
