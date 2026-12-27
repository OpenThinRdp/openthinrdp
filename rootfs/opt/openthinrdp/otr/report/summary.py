"""status\\SUMMARY.csv (one line per device) and the sessions open on the other devices, for the kiosk."""

import re
import time
from calendar import timegm

from .. import conf, elsewhere, events, files, paths
from .share import Share

COLUMNS = (
    "STATE",
    "HOSTNAME",
    "IP",
    "MAC",
    "NETWORK",
    "DEFAULT_USER",
    "SESSION",
    "UPDATED",
    "TIME_SYNC",
    "MONITORS",
    "FAILED_UNITS",
    "SOFTWARE",
    "FREERDP",
    "CENTRAL_CONFIG",
)
# bytes: a device writes a status of a few KB, and any of them can write anything in status\\
MOST_STATUS = 64 << 10
MOST_SUMMARY = 16 << 20
STALE_MINUTES = 15
ELSEWHERE_MINUTES = 10  # a device switched off abruptly does not block anybody
TIMES = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d(:\d\d)?")


def minutes_ago(report: dict[str, str], now: float) -> int:
    """Since the report was made; UPDATED_UTC counts when there is one (a device of another time zone must not look
    off)."""
    try:
        if report.get("UPDATED_UTC"):
            then: float = timegm(time.strptime(report["UPDATED_UTC"], events.UTC))
        else:
            then = time.mktime(time.strptime(report.get("UPDATED", ""), events.TIME))
    except ValueError:
        then = 0.0
    return int((now - then) / 60)


def cell(value: str) -> str:
    """Quoted, and one a spreadsheet would read as a formula with an apostrophe."""
    if value.startswith(("=", "+", "@", "-")):
        value = f"'{value}"
    return '"' + value.replace('"', '""') + '"'


def row(report: dict[str, str], now: float) -> str:
    get = {key: report.get(key, "").replace(";", "") for key in COLUMNS}
    minutes = minutes_ago(report, now)
    if minutes > STALE_MINUTES:
        state = f"NOT UPDATED for {minutes} min (off or offline)"
    elif minutes < -STALE_MINUTES:
        state = f"CLOCK WRONG, {-minutes} min ahead"
    elif get["FAILED_UNITS"] not in ("", "none"):
        state = "FAILED units"
    else:
        state = "ok"
    return ";".join(cell(state if key == "STATE" else get[key]) for key in COLUMNS)


def due(share: Share, own: dict[str, str], now: float) -> bool:
    """Older than half the interval of the reports, or this device's own line is not what it was (the times apart)."""
    summary = share.root / "status/SUMMARY.csv"
    try:
        # both times are those of the server of the folder
        age = (share.root / f"status/{own['HOSTNAME']}.txt").stat().st_mtime - summary.stat().st_mtime
    except OSError:
        return True
    if age >= conf.Layers().report_minutes() * 30:
        return True
    name = cell(own["HOSTNAME"])
    lines = files.lines(files.read(summary, MOST_SUMMARY))
    before = next((line for line in lines if line.split(";")[1:2] == [name]), "")
    return TIMES.sub("", before) != TIMES.sub("", row(own, now))


def _reports(share: Share) -> list[dict[str, str]]:
    """The last report of every device, as each of them wrote it."""
    texts = (files.read(share.root / "status" / name, MOST_STATUS) for name in share.names("status", "*.txt"))
    return [conf.parse(text) for text in texts if text is not None]


def write(share: Share, own: str) -> None:
    now, device = time.time(), conf.parse(own)
    reports = _reports(share)
    if due(share, device, now):
        # in status\, the only folder the devices need to write to (docs/management.md#account)
        rows = "".join(f"{row(r, now)}\n" for r in reports)
        new = paths.LOG / "summary.csv"
        new.write_bytes(files.to_bytes(f"\ufeff{';'.join(COLUMNS)}\n{rows}"))
        share.put(new, "status/SUMMARY.csv")
        new.unlink()
    others = [r for r in reports if r.get("HOSTNAME") != device["HOSTNAME"]]
    # one far ahead either way says nothing of now
    elsewhere.keep([r for r in others if abs(minutes_ago(r, now)) <= ELSEWHERE_MINUTES])
