"""What the tests of test_schedule*.py share."""

import unittest
from datetime import datetime

import fakes
import places
from fakes import layers
from otr import asking, device, jobs, paths, schedule, shell, texts


def at(text: str) -> datetime:
    return datetime.fromisoformat(text)


def job(line: str) -> jobs.Job:
    found = jobs.Job.parse(line)
    assert found
    return found


class StoodIn(unittest.TestCase):
    """The clock chip, the state and the programs stood in for."""

    def setUp(self) -> None:
        self.dir = places.folder_of(self)
        self.events: list[str] = []
        self.ran: list[tuple[str, ...]] = []
        self.users: list[str | None] = [None]
        self.answer = 0
        fakes.patch_all(
            self,
            (
                (paths, "STATE", self.dir),
                *places.under(self.dir, schedule, OFF_STATE="off", BOOT_SEEN="boot", ALARM_FAILED="err", RTC="rtc"),
                (jobs, "FILE", self.dir / "jobs.conf"),
                (jobs.work, "DIR", self.dir),
                (jobs.work, "NOW", self.dir / "now"),
                (paths, "RUN", self.dir),
                (schedule.events, "event", self.events.append),
                (shell, "succeeds", self.succeeds),
                (asking.shell, "code", lambda *_, **__: self.answer),
                (device, "session", lambda: self.users[0] if len(self.users) == 1 else self.users.pop(0)),
                (device, "updating", lambda: None),
                (schedule.time, "sleep", lambda _: None),
                (jobs.socket, "gethostname", lambda: "thin1"),
            ),
        )
        self.say = texts.Texts("en")

    def succeeds(self, *command: str) -> bool:
        self.ran.append(command)
        return True

    def jobs(self, *lines: str, now: str = "2027-03-01 09:01") -> None:
        (self.dir / "jobs.conf").write_text("\ufeff# comment\r\n" + "".join(f"{line}\r\n" for line in lines))
        self.ran.clear()
        jobs.run_jobs(at(now), at("2027-03-01 08:00"), layers(), self.say)

    def last(self) -> str:
        return (self.dir / "jobs-last").read_text()
