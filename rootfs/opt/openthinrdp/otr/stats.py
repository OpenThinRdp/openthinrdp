"""stats.sh: the anonymous data for the project (ANON_STATS; docs/privacy.md says the same, item by item). Runs as root,
from the report.    stats.sh: send when due.    stats.sh --print: what would be sent ("event key=value"), nothing is
sent.

full (the default)  once a week what the device is, how it is used and how well it runs ("otr_week"); what went wrong at
once errors              only what went wrong ("otr_errors"), at once: counts per kind, with a code or a name, and on
what off                 nothing Never: the name of the device, its addresses, users, domain, servers, settings or
anything typed. Sent to PostHog in the EU: no person profile; the country and city PostHog finds from the address are
kept, the address is not. Every event carries a random number made on the device at its first send, nothing derived from
the hardware or a name; turning the data off deletes it."""

import fcntl
import json
import os
import re
import sys
import time
import urllib.request
import uuid
from datetime import UTC, datetime

from . import conf, files, paths
from .stats_data import Data, Stamps
from .stats_log import Item

URL = "https://eu.i.posthog.com/batch/"
KEY = "phc_BEG5o8qxzJmJpuRfKbA9EZ6TvTy35NeDUFGWfbQx2cFx"  # the project key of PostHog: public, it can only send
# the words of ANON_STATS, as settings.schema takes them
ERRORS_ONLY = ("errors", "errori", "error", "errors-only", "fouten")
FULL = ("", "full", "on", "yes", "1", "true", "all", "completo", "tutto", "volledig")
UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")


def device_id() -> str:
    """The anonymous id, made at the first send; kept in memory when the disk does not take it."""
    kept, memory = paths.STATE / "anon-id", Stamps.memory / "anon-id"
    for path in (kept, memory):
        if UUID4.fullmatch(found := (files.read(path) or "").strip()):
            return found
    made = str(uuid.uuid4())
    try:
        files.write(kept, f"{made}\n")
    except OSError:
        memory.parent.mkdir(parents=True, exist_ok=True)
        files.write(memory, f"{made}\n")
    return made


def number(value: object) -> object:
    """A value that reads as a number is sent as one."""
    text = str(value)
    if text.lstrip("-").isdigit():
        return int(text)
    return float(text) if text.replace(".", "", 1).lstrip("-").isdigit() else text


def request(items: list[Item], identity: str) -> bytes:
    events: dict[str, dict[str, object]] = {}
    for event, key, value in items:
        properties = events.setdefault(event, {"$process_person_profile": False, "$lib": "openthinrdp"})
        if key in ("usb", "detail"):
            listed = properties.setdefault(key, [])
            assert isinstance(listed, list)
            listed.append(number(value))
        else:
            properties[key] = number(value)
    now = datetime.now(UTC).isoformat()
    batch = [{"event": e, "distinct_id": identity, "timestamp": now, "properties": p} for e, p in events.items()]
    return json.dumps({"api_key": KEY, "batch": batch}).encode()


def post(items: list[Item]) -> bool:
    """One request with every event; true when PostHog answers 200."""
    message = urllib.request.Request(
        os.environ.get("OTR_STATS_URL") or URL,
        data=request(items, device_id()),
        headers={"Content-Type": "application/json", "User-Agent": "OpenThinRDP"},
    )
    try:
        with urllib.request.urlopen(message, timeout=15) as answer:
            return answer.status == 200
    except (OSError, ValueError):
        return False


def _errors_wait(data: Data, sent_errors: int) -> bool:
    """With no week due: nothing to look at yet, or errors sent too little ago."""
    stamps, now = data.stamps, data.now
    # looking costs a read of the journal: only when something new was written, or every hour (the kernel's errors)
    seen = stamps.time("stats-errors-checked")
    written = paths.EVENTS.stat().st_mtime if paths.EVENTS.is_file() else 0
    if int(written) <= seen and now - seen < 3600:
        return True
    # errors sent less than 10 minutes ago: the next ones together, at a later report
    recent = now - sent_errors < 600
    stamps.set("stats-errors-checked", sent_errors if recent else int(time.time()))
    return recent


def _mark(data: Data, week: bool, sent: set[str]) -> None:
    if week:
        data.stamps.set("stats-sent", data.now)
        data.stamps.set("stats-version", data.now, data.version)
    for event, name in (
        ("otr_errors", "stats-errors-sent"),
        ("otr_first", "stats-first-connection"),
        ("otr_hardware", "stats-hardware-sent"),
    ):
        if event in sent:
            data.stamps.set(name, data.now)


def send(data: Data, level: str) -> None:
    """When: what went wrong at once (the first error at the next report, more of them together, at most a send every 10
    minutes); the week every 7 days, and at once after an update."""
    week = data.week_due()
    sent_errors = data.stamps.time("stats-errors-sent")
    if not week and _errors_wait(data, sent_errors):
        return
    items = data.everything(level, week, max(data.week_since(), sent_errors))
    # nothing to send (errors only, or nothing went wrong): the week is checked
    if items and not post(items):
        (paths.STATE / "stats-errors-checked").unlink(missing_ok=True)  # no Internet: tried again at the next report
        return
    _mark(data, week, {event for event, _, _ in items})


def level(settings: conf.Layers, given: str = "") -> str:
    """How much is sent: full, errors or off; GIVEN instead of the setting. Full while a feature in beta is on (the
    sign-in with a PIN, a badge or a QR card), to find what goes wrong with it (docs/privacy.md)."""
    if settings.get("SIGNIN") not in ("", "password"):
        return "full"
    word = (given or settings.get("ANON_STATS")).lower()
    if word in ERRORS_ONLY:
        return "errors"
    # a word nobody knows (a near miss of "off") is the most private level: nothing is sent for a typing error
    return "full" if word in FULL else "off"


def forget() -> None:
    """The stable id goes with the data: turned on again, a new one."""
    for file in (paths.STATE / "anon-id", paths.STATE / "anon-id.new", Stamps.memory / "anon-id"):
        file.unlink(missing_ok=True)


def main(arguments: list[str]) -> int:
    given = level(conf.Layers(), os.environ.get("OTR_STATS_ANON", ""))
    data = Data(printing=arguments[:1] == ["--print"])
    if data.printing:
        items = data.everything(given, True, data.week_since())
        sys.stdout.write("".join(f"{event} {key}={value}\n" for event, key, value in items))
    elif given == "off":
        forget()
    else:
        # one send at a time (the report starts this every few minutes and at every new event)
        with open(paths.STATE / "stats.lock", "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return 0
            send(data, given)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
