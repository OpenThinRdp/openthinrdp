"""What the device's own records say, as numbers and fixed words for the statistics: the event log (sessions, sign-ins,
what went wrong) and the journal (the kernel, stops without a shutdown). Never the text of a message."""

import json
import re
import statistics
import time
from collections import Counter

from . import events, files, paths, shell

Item = tuple[str, str, object]  # event, key, value
# numbers of the event log, which the kiosk writes too: none that int() or float() would not take
WHOLE = r"[0-9]{1,9}"
NUMBER = WHOLE + r"(?:\.[0-9]{1,9})?"

# what went wrong: a line of the event log -> a fixed kind, with the exit code of FreeRDP (never the text of a message)
PROBLEMS = tuple(
    (re.compile(pattern), kind)
    for pattern, kind in (
        (r"watchdog: FreeRDP received nothing over UDP", "udp-stalled"),
        (r"power off with a session still open", "switched-off-in-session"),
        (r"watchdog: FreeRDP ", "session-frozen"),
        (r"no desktop after [0-9]+ s, stopped", "connect-timeout"),
        (r"session of .* DROPPED after .*\(VM restarting, code [0-9]+\): ", "session-dropped vm-restart"),
        (r"session of .* DROPPED after .*, code ([0-9]+)\): ", r"session-dropped \1"),
        (
            r"session of .* dropped after .* before the desktop was ready \(code ([0-9]+)\)",
            r"dropped-before-desktop \1",
        ),
        (r"connection check of .*: (name|off|rdp-off|far|rdp-answers)$", r"cannot-connect \1"),
        (r"connection check after saving: (name|off|rdp-off|far)$", r"setup-check \1"),
        (r"connected after the connection help \(([a-z-]+)\)", r"connected-after-help \1"),
        (r"sign-in refused for .* \(code ([0-9]+)\)", r"sign-in-refused \1"),
        (r"software update .* FAILED", "update-failed"),
        (r"the settings screen failed", "screen-failed"),
        (r"hardware test: .*, [1-9][0-9]* problems$", "hardware-test-problems"),
    )
)

# the kernel: a program that crashed, the graphics stuck, errors of the kernel itself
KERNEL = tuple(
    (re.compile(pattern), kind)
    for pattern, kind in (
        (r"^([A-Za-z0-9_.-]+)\[[0-9]+\]: segfault at ", r"crash \1"),
        (r"GPU HANG|gpu hang|ring [a-z0-9]+ timeout", "graphics-hang"),
        (r"Oops|BUG: |Kernel panic|general protection fault", "kernel-error"),
    )
)


# one line for each access (session/access.py), sent as an event of its own: fixed words and numbers only, so that
# nothing else of a line can leave the device
_PHASE = "(?:network|name|reachable|security|login|broker|vm|desktop)"
ACCESS = re.compile(
    r"^.{19} access: via=(?P<via>(?:broker|direct)(?:\+gateway)?(?:\+vpn)?) "
    rf"phase=(?P<phase>{_PHASE}) outcome=(?P<outcome>ok|failed|cancelled|gave-up) "
    r"reason=(?P<reason>[A-Z0-9_]{1,60}|-) ntstatus=(?P<ntstatus>0x[0-9a-f]{8}) "
    rf"statuses=(?P<statuses>{WHOLE}) last_status=(?P<last_status>0x[0-9a-f]{{1,8}}) "
    rf"attempts=(?P<attempts>{WHOLE}) waited=(?P<wait_s>{WHOLE}) wol=(?P<wol>yes|no) "
    rf"again=(?P<reconnection>yes|no) times=(?P<times>(?:{_PHASE}:{WHOLE},?)+|-)$"
)
ACCESSES = 50  # at most in one send, the latest
NOTHING = ("-", "0x00000000", "0x0")  # a property with nothing to say is left out


def accesses(since: float, failed_only: bool) -> list[dict[str, str]]:
    """The properties of the accesses since SINCE."""
    found = [match.groupdict() for line in since_lines(since) if (match := ACCESS.search(line))]
    if failed_only:
        found = [each for each in found if each["outcome"] in ("failed", "gave-up")]
    for each in found:
        times = each.pop("times")
        if times != "-":
            each.update((f"s_{phase}", seconds) for phase, seconds in (t.split(":") for t in times.split(",") if t))
    return [{key: value for key, value in each.items() if value not in NOTHING} for each in found[-ACCESSES:]]


def when(seconds: float) -> str:
    return time.strftime(events.TIME, time.localtime(seconds))


def since_lines(since: float) -> list[str]:
    """The events after SINCE."""
    start = when(since)
    return [line for line in events.read(files.old) if line[:19] > start]


def first_of(rules: tuple[tuple[re.Pattern[str], str], ...], line: str) -> str:
    """What the first rule that knows LINE makes of it; "" = none does."""
    return next((match.expand(kind) for pattern, kind in rules if (match := pattern.search(line))), "")


def _sessions(lines: list[str]) -> list[tuple[str, object]]:
    """How many sessions, for how long, over what and how quick."""
    sessions = [line[:10] for line in lines if re.search(r" session of .* opened \(", line)]
    quality = [line for line in lines if " session quality of " in line]
    latency = [float(x) for line in quality for x in re.findall(rf"latency ({NUMBER}) ms", line)]
    minutes = sum(
        int(n) / (1 if unit == "min" else 60)
        for line in quality
        for n, unit in re.findall(rf"kbit/s\), ({WHOLE}) (s|min)", line)
    )
    over = Counter(line[-3:] for line in quality if line.endswith((", over UDP", ", over TCP")))
    found: list[tuple[str, object]] = [
        ("sessions", len(sessions)),
        ("days_used", len(set(sessions))),
        ("session_hours", f"{minutes / 60:.1f}"),
    ]
    if over:
        found += [("sessions_udp", over["UDP"]), ("sessions_tcp", over["TCP"])]
    if latency:
        found.append(("latency_ms", f"{statistics.median(latency):.1f}"))
    return found


def _signins(text: str) -> list[tuple[str, object]]:
    """How long a sign-in takes, step by step, and the start of the device."""
    times = rf"\(broker ({NUMBER}) s, VM ({NUMBER}) s, Windows ({NUMBER}) s\)"
    steps = re.findall(rf" sign-in of .*: ({NUMBER}) s {times}", text)
    start = [int(x) for x in re.findall(rf" sign-in screen ready ({WHOLE}) s after power on", text)]
    keys = ("signin_s", "signin_broker_s", "signin_vm_s", "signin_windows_s")
    found: list[tuple[str, object]] = [
        (key, f"{statistics.median(map(float, column)):.1f}") for key, column in zip(keys, zip(*steps))
    ]
    if start:
        found.append(("start_to_signin_s", int(statistics.median(start))))
    return found


def usage(since: float) -> list[Item]:
    """How the device was used and how fast it was, from its event log: numbers only (medians)."""
    lines = since_lines(since)
    found = _sessions(lines) + _signins("\n".join(lines))
    return [("otr_week", key, value) for key, value in found]


def first_desktop(lines: list[str]) -> tuple[int, str, str] | None:
    """(the failed attempts, the last help shown, the line of the first desktop); None: there was none."""
    attempts, shown = 0, "none"
    for line in lines:
        attempts += bool(re.search(r" attempt [0-9]+ for .* failed after ", line))
        if found := re.search(r" connection help shown \([a-z]+\): ([a-z-]+)$", line):
            shown = found[1]
        if re.search(r" session of .* opened \(", line):
            return attempts, shown, line
    return None


def failed_checks(report: str) -> list[tuple[str, str]]:
    """(WARN or FAIL, the name of the check) of the report of the hardware test."""
    return re.findall(r"^- `(WARN|FAIL)` \*\*([^*]+)\*\*", report, re.MULTILINE)


def check_key(name: str, between: str) -> str:
    """The name of a check of the hardware test as the statistics write it."""
    return name.lower().replace(" ", between)


def hardware_test_problems(report: str) -> list[str]:
    """The names of the checks that failed, sound or graphics missing, the firmware files the image lacks; never what a
    check found."""
    checks = failed_checks(report)
    found = [f"hardware-test-fail {check_key(name, '-')}" for level, name in checks if level == "FAIL"]
    found += [
        f"hardware-test-warn {check_key(name, '-')}"
        for level, name in checks
        if level == "WARN" and name in ("Graphics driver", "Sound")
    ]
    for listed in re.findall(r"^- `WARN` \*\*Missing firmware\*\*: (.*)$", report, re.MULTILINE):
        for line in listed.split(";"):
            if name := re.search(r".*failed to load ([^ ]+)", line) or re.search(r".*load for ([^ ]+)", line):
                found.append(f"missing-firmware {re.sub(r'[^A-Za-z0-9._+-]', '_', name[1])[:60]}")
    return found


def unclean_stops(since: float) -> int:
    """The starts that ended without a shutdown since SINCE: a power cut, or frozen and switched off by hand."""
    try:
        boots = json.loads(shell.output("journalctl", "--list-boots", "-q", "--no-pager", "-o", "json"))
        ended = [b["index"] for b in boots[-31:] if b["index"] < 0 and b["last_entry"] / 1e6 >= since]
    except (ValueError, KeyError, TypeError):
        return 0
    last = (shell.output("journalctl", "-b", str(i), "-n", "1", "-q", "--no-pager", "-o", "short-unix") for i in ended)
    return sum(
        files.digits(seconds := line.partition(".")[0]) and int(seconds) >= since and "Journal stopped" not in line
        for line in last
    )


def problems(since: float) -> list[str]:
    """What went wrong since SINCE, one "kind" or "kind code" per occurrence."""
    lines = since_lines(since)
    found = [kind for line in lines if (kind := first_of(PROBLEMS, line))]
    if any("hardware test: " in line for line in lines):
        found += hardware_test_problems(files.read(paths.LOG / paths.SELFTEST_LOG) or "")
    kernel = files.lines(shell.output("journalctl", "-k", "-q", "--no-pager", "-o", "cat", "--since", f"@{int(since)}"))
    found += [kind for line in kernel if (kind := first_of(KERNEL, line))]
    return found + ["stopped-without-shutdown"] * unclean_stops(since)
