"""What FreeRDP says of the session, a JSON object per line (client/X11/xf_events.h of our build), kept as where the
session is."""

import enum
import json
from dataclasses import dataclass, field, replace

# Windows 10 and 11 open it with the desktop of the user, not at the welcome
SHELL_CHANNEL = "TextInput_ServerToClientDVC"
# the status PDUs of a broker that loads, wakes or boots a virtual machine ([MS-RDPBCGR] 2.2.5.2)
VM_STATUSES = range(0x501, 0x506)

# the phases of a way to a desktop, in their order: the statistics say where one stopped and how long each took
PHASES = ("network", "name", "reachable", "security", "login", "broker", "vm", "desktop")


class Stage(enum.IntEnum):
    STARTED = 0  # FreeRDP runs
    ANSWERED = 1  # the server speaks RDP: with a broker, the broker
    MOVED = 2  # sent on to another server: the broker has made the virtual machine ready
    WINDOW = 3  # the window of the session is on the screen, maybe at the welcome of Windows
    DESKTOP = 4  # the desktop of the user is ready


@dataclass(frozen=True)
class End:
    """How FreeRDP ended, in its own words."""

    code: int
    info: int = 0  # why, as the server said it (MS-RDPBCGR 2.2.5.1.1); 0 = it did not
    error: str = ""  # ERRCONNECT_...
    info_name: str = ""  # ERRINFO_...
    udp_broke: bool = False  # its UDP tunnel went silent and that ended the connection
    by_key: bool = False  # the key of SESSION_CLOSE_KEY was pressed
    state: str = ""  # CONNECTION_STATE_..., what the last connection got to
    statuses: int | None = None  # status PDUs of it; None = a FreeRDP that does not count them
    last_status: int = 0
    ntstatus: int = 0  # what NLA failed with
    last_error: int = 0  # as a number: a short code of an RD Gateway has no name in ERROR

    @property
    def words(self) -> str:
        """Why, for the events."""
        return self.info_name if self.info else self.error


@dataclass
class Traffic:
    """The quality of the session, from the lines that say it is alive."""

    samples: int = 0
    delay_total: int = 0  # ms
    delay_most: int = 0
    received: int = 0  # bytes since the start
    peak: int = 0  # kbit/s between two lines
    udp: bool = False  # over UDP, at least once
    first: tuple[float, int] | None = None
    last: tuple[float, int] = (0.0, 0)

    def add(self, now: float, received: int, delay: int, *, udp: bool) -> None:
        if self.first is None:
            self.first = self.last = (now, received)
        if delay > 0:
            self.samples += 1
            self.delay_total += delay
            self.delay_most = max(self.delay_most, delay)
        seconds, more = now - self.last[0], received - self.last[1]
        if seconds >= 1:
            self.peak = max(self.peak, round(more * 8 / 1000 / seconds))
            self.last = (now, received)
        self.received = received
        self.udp = self.udp or udp

    def measured(self) -> tuple[int, float]:
        """The bytes and the seconds from the first line to the last one the peak counts. What came before the first
        is in no interval, so not in the average either: it would be above the peak."""
        if self.first is None:
            return 0, 0.0
        return self.last[1] - self.first[1], self.last[0] - self.first[0]


@dataclass
class Progress:
    """NOW is a clock that only goes forward (time.monotonic)."""

    now: float
    stage: Stage = Stage.STARTED
    server: tuple[str, int] | None = None  # the one it talks to now
    reached: dict[Stage, float] = field(default_factory=dict)
    address: str = ""  # the numbers it connected to; "" through a gateway or a proxy
    heard: float = 0.0  # the last line: from the window on there is one every 5 s
    udp: bool = False
    end: End | None = None
    traffic: Traffic = field(default_factory=Traffic)
    statuses: int = 0  # the status PDUs heard, of every connection of this run
    last_status: int = 0
    vm_starting: bool = False  # a broker said it loads, wakes or boots a VM, on any connection of this run
    marks: list[tuple[str, float]] = field(default_factory=list)  # (phase, when it started)

    def __post_init__(self) -> None:
        self.reached[Stage.STARTED] = self.heard = self.now
        self.marks.append(("reachable", self.now))

    def _reach(self, stage: Stage, now: float) -> None:
        if stage > self.stage:
            for passed in range(self.stage + 1, stage + 1):
                self.reached[Stage(passed)] = now
            self.stage = stage

    def begin(self, now: float) -> None:
        """FreeRDP starts: what was made ready before is not its time."""
        self.marks = [("reachable", now)]

    def _mark(self, phase: str, now: float) -> None:
        if PHASES.index(phase) > PHASES.index(self.marks[-1][0]):
            self.marks.append((phase, now))

    def durations(self, until: float) -> dict[str, float]:
        """Seconds in each phase, up to the window of the session, UNTIL without one."""
        until = self.reached.get(Stage.WINDOW, until)
        ends = [start for _, start in self.marks[1:]] + [until]
        return {phase: max(0.0, end - start) for (phase, start), end in zip(self.marks, ends)}

    def _connecting(self, server: tuple[str, int], now: float) -> None:
        self._mark("security", now)
        if self.server is not None and self.stage >= Stage.ANSWERED and server != self.server:
            self._reach(Stage.MOVED, now)
            self._mark("vm", now)
        self.server = server

    def _status(self, code: int, now: float) -> None:
        self.statuses += 1
        self.last_status = code
        self.vm_starting = self.vm_starting or code in VM_STATUSES
        if self.stage < Stage.MOVED:
            self._mark("broker", now)

    def _ended(self, said: dict[str, object], end: End) -> None:
        """END and what a newer FreeRDP of ours says beside it."""

        def number(key: str) -> int:
            return value if isinstance(value := said.get(key), int) else 0

        self.end = replace(
            end,
            state=str(said.get("state", "")),
            statuses=number("statuses") if "statuses" in said else None,
            last_status=number("last_status"),
            ntstatus=number("ntstatus"),
            last_error=number("last_error"),
        )

    def line(self, line: str, now: float) -> None:
        """A line that is not understood is of a newer FreeRDP: it only says that it is alive."""
        self.heard = now
        try:
            said = json.loads(line)
        except ValueError:
            return
        match said:
            case {"event": "connecting", "server": str(name), "port": int(port)}:
                self._connecting((name, port), now)
            case {"event": "answered"}:
                self.address = str(said.get("address", ""))
                self._mark("desktop" if self.stage >= Stage.MOVED else "login", now)
                self._reach(Stage.ANSWERED, now)
            case {"event": "status", "code": int(code)}:
                self._status(code, now)
            case {"event": "window"}:
                self._reach(Stage.WINDOW, now)
            case {"event": "channel", "name": name} if name == SHELL_CHANNEL:
                self._reach(Stage.DESKTOP, now)
            case {"event": "alive", "udp": bool(udp), "received": int(received), "rtt": int(delay)}:
                self.udp = udp
                self.traffic.add(now, received, delay, udp=udp)
            case {
                "event": "ended",
                "code": int(code),
                "info": int(info),
                "error": str(error),
                "info_name": str(info_name),
            }:
                udp_broke, by_key = said.get("udp_broke") is True, said.get("by") == "key"
                self._ended(said, End(code, info, error, info_name, udp_broke, by_key))

    def silent(self, now: float) -> float:
        """Seconds without a word, once there is one every 5 s: a FreeRDP that is stuck, stopped, or without its
        server."""
        return now - self.heard if self.stage >= Stage.WINDOW else 0.0
