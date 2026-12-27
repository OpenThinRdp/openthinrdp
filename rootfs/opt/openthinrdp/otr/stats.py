"""run stats: the anonymous data for the project (ANON_STATS; docs/privacy.md says the same, item by item). Runs as
root, from the report.
    run stats           send when due
    run stats --print   what would be sent ("event key=value"), nothing is sent.
    run stats --report  the report of the last hardware test, at whatever level: somebody pressed Send under it

full (the default)  once a week what the device is, how it is used and how well it runs ("otr_week"); what went wrong
                    at once; how each access went ("otr_access")
errors              only what went wrong ("otr_errors"), at once: counts per kind, with a code or a name, and on what;
                    of the accesses those that failed
off                 nothing

Never: the name of the device, its addresses, users, domain, servers, settings or anything typed. Sent to PostHog in the
EU: no person profile; the country and city PostHog finds from the address are kept, the address is not. Every event
carries a random number made on the device at its first send, nothing derived from the hardware or a name; turning the
data off deletes it."""

import http.client
import json
import os
import re
import sys
import time
import urllib.request
import uuid
from datetime import UTC, datetime

from . import conf, events, files, paths
from .settings import schema
from .stats_data import Data, Stamps
from .stats_log import Item

URL = "https://eu.i.posthog.com/batch/"
KEY = "phc_BEG5o8qxzJmJpuRfKbA9EZ6TvTy35NeDUFGWfbQx2cFx"  # the project key of PostHog: public, it can only send
UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")


def device_id() -> str:
    """The anonymous id, made at the first send; kept in memory when the disk does not take it."""
    kept, memory = paths.STATE / "anon-id", Stamps.memory / "anon-id"
    for path in (kept, memory):
        if UUID4.fullmatch(found := files.old(path).strip()):  # not read: no second id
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
    if files.digits(text.lstrip("-")):
        return int(text)
    return float(text) if files.digits(text.replace(".", "", 1).lstrip("-")) else text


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
    # "otr_access/3" is one access of several: the same event name in PostHog
    batch = [
        {"event": e.partition("/")[0], "distinct_id": identity, "timestamp": now, "properties": p}
        for e, p in events.items()
    ]
    return json.dumps({"api_key": KEY, "batch": batch}).encode()


def post(items: list[Item], identity: str = "") -> bool:
    """One request with every event, from IDENTITY (empty: the anonymous id of the device); true when PostHog answers
    200."""
    message = urllib.request.Request(
        URL,
        data=request(items, identity or device_id()),
        headers={"Content-Type": "application/json", "User-Agent": "OpenThinRDP"},
    )
    try:
        # a constant https address
        # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
        with urllib.request.urlopen(message, timeout=15) as answer:
            return bool(answer.status == 200)
    except (OSError, ValueError, http.client.HTTPException):
        return False


def _errors_wait(data: Data, sent_errors: int) -> bool:
    """With no week due: nothing to look at yet, or errors sent too little ago."""
    stamps, now = data.stamps, data.now
    # looking costs a read of the journal: only when something new was written, or every hour (the kernel's errors)
    seen = stamps.time("stats-errors-checked")
    written = paths.EVENTS.stat().st_mtime if paths.EVENTS.is_file() else 0
    if int(written) <= seen and now - seen < 3600:
        return True
    # errors or accesses sent less than 10 minutes ago: the next ones together, at a later report
    last = max(sent_errors, stamps.time("stats-access-sent"))
    recent = now - last < 600
    stamps.set("stats-errors-checked", last if recent else int(time.time()))
    return recent


def _mark(data: Data, week: bool, sent: set[str]) -> None:
    if week:
        data.stamps.set("stats-sent", data.now)
        data.stamps.set("stats-version", data.now, data.version)
    for event, name in (
        ("otr_errors", "stats-errors-sent"),
        ("otr_first", "stats-first-connection"),
        ("otr_hardware", "stats-hardware-sent"),
        ("otr_access", "stats-access-sent"),
    ):
        if any(each.partition("/")[0] == event for each in sent):
            data.stamps.set(name, data.now)


def send(data: Data, level: str) -> None:
    """When: what went wrong at once (the first error at the next report, more of them together, at most a send every 10
    minutes); the week every 7 days, and at once after an update."""
    # looking costs a read of the whole journal of a week: with no Internet, not again at every report
    if data.now - data.stamps.time("stats-failed") < 3600:
        return
    week = data.week_due()
    sent_errors = data.stamps.time("stats-errors-sent")
    if not week and _errors_wait(data, sent_errors):
        return
    items = data.everything(level, week, max(data.week_since(), sent_errors))
    # nothing to send (errors only, or nothing went wrong): the week is checked
    if items and not post(items):
        data.stamps.forget("stats-errors-checked")  # no Internet: the same errors go when it is tried again
        data.stamps.set("stats-failed", data.now)
        return
    _mark(data, week, {event for event, _, _ in items})


def send_report(data: Data, level: str) -> bool:
    """The whole report of the last hardware test, as the screen shows it. With the data off it is the only thing sent,
    tied to nothing: an id of its own that is not kept, no site."""
    if not (report := files.read(paths.LOG / paths.SELFTEST_LOG)):
        return False
    items: list[Item] = [*data.base("otr_hardware_report"), ("otr_hardware_report", "report", report)]
    identity = ""
    if level == "off":
        items, identity = [item for item in items if item[1] != "site"], str(uuid.uuid4())
    sent = post(items, identity)
    events.event(f"hardware report {'sent' if sent else 'not sent'} to the project")
    return sent


def level(settings: conf.Layers, given: str = "") -> str:
    """How much is sent: full, errors or off; GIVEN instead of the setting. Full while a feature in beta is on (the
    sign-in with a PIN, a badge or a QR card, the protected sign-in), to find what goes wrong with it
    (docs/privacy.md)."""
    if settings.get("SIGNIN") not in ("", "password") or settings.get("RDP_REMOTE_GUARD") == "on":
        return "full"
    word = (given or settings.get("ANON_STATS")).lower()
    # a word nobody knows (a near miss of "off") is the most private level: nothing is sent for a typing error
    return schema.load().settings["ANON_STATS"].words().get(word or "full", "off")


def forget() -> None:
    """The stable id goes with the data: turned on again, a new one."""
    # .new: the first name of the id in the versions before 0.5.0, left there by a power cut
    for file in (paths.STATE / "anon-id", paths.STATE / "anon-id.new", Stamps.memory / "anon-id"):
        file.unlink(missing_ok=True)


def main(arguments: list[str]) -> int:
    if (settings := conf.for_a_program()) is None:
        return 1  # off may be what they say
    given = level(settings, os.environ.get("OTR_STATS_ANON", ""))
    data = Data(printing=arguments[:1] == ["--print"])
    if arguments[:1] == ["--report"]:
        return 0 if send_report(data, given) else 1
    if data.printing:
        items = data.everything(given, True, data.week_since())
        sys.stdout.write("".join(f"{event} {key}={value}\n" for event, key, value in items))
    elif given == "off":
        forget()
    else:
        # one send at a time (the report starts this every few minutes and at every new event)
        with files.locked(paths.STATE / "stats.lock", 0) as mine:
            if mine:
                send(data, given)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
